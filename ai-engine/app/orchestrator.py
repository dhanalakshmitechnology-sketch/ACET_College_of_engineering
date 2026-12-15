import asyncio
import time
from typing import Dict, List, Tuple

import docker
from docker.errors import NotFound
import httpx

from app.config import settings
from app.logging_config import logger
from app.prometheus_scraper import ClusterMetricsSnapshot


class AutonomousOrchestrator:
    """Executes self-healing, auto-scaling, and dynamic LB weight updates across Docker or Kubernetes."""

    def __init__(self) -> None:
        self._last_scale_ts: float = 0.0
        self._docker_client = None
        self._k8s_apps_api = None

        if settings.orchestration_mode == "docker":
            try:
                self._docker_client = docker.from_env()
                self._docker_client.ping()
                logger.info("Connected to Docker Engine API for autonomous orchestration")
            except Exception as exc:
                logger.warning("Docker Engine API unavailable", extra={"error": str(exc)})
                self._docker_client = None
        elif settings.orchestration_mode == "kubernetes":
            try:
                from kubernetes import client as k8s_client, config as k8s_config

                k8s_config.load_incluster_config()
                self._k8s_apps_api = k8s_client.AppsV1Api()
                logger.info("Connected to Kubernetes API via in-cluster ServiceAccount")
            except Exception as exc:
                logger.warning("Kubernetes API unavailable", extra={"error": str(exc)})
                self._k8s_apps_api = None

    def _list_docker_backends_sync(self) -> List[Dict]:
        if self._docker_client is None:
            return []
        containers = self._docker_client.containers.list(
            all=True, filters={"label": "com.acet.role=backend"}
        )
        out = []
        for c in containers:
            node_id = c.labels.get("com.acet.node_id") or c.name.replace("acet-", "")
            out.append(
                {
                    "id": c.id,
                    "name": c.name,
                    "node_id": node_id,
                    "status": c.status,
                }
            )
        out.sort(key=lambda x: x["node_id"])
        return out

    async def get_active_node_count(self) -> int:
        if settings.orchestration_mode == "docker" and self._docker_client is not None:
            nodes = await asyncio.to_thread(self._list_docker_backends_sync)
            return sum(1 for n in nodes if n["status"] == "running")
        if settings.orchestration_mode == "kubernetes" and self._k8s_apps_api is not None:
            try:
                dep = await asyncio.to_thread(
                    self._k8s_apps_api.read_namespaced_deployment_scale,
                    settings.k8s_deployment_name,
                    settings.k8s_namespace,
                )
                return int(dep.status.replicas or settings.min_replicas)
            except Exception:
                pass
        return 3

    async def _wait_for_node_health(self, node_id: str, timeout_sec: float = 18.0) -> bool:
        deadline = time.monotonic() + timeout_sec
        url = f"http://{node_id}:8000/health"
        async with httpx.AsyncClient() as client:
            while time.monotonic() < deadline:
                try:
                    resp = await client.get(url, timeout=1.5)
                    if resp.status_code == 200:
                        return True
                except Exception:
                    pass
                await asyncio.sleep(1.0)
        return False

    async def _sync_load_balancer(self, per_node_cpu: Dict[str, float]) -> None:
        if settings.orchestration_mode != "docker":
            return
        nodes = await asyncio.to_thread(self._list_docker_backends_sync)
        running_nodes = [n["node_id"] for n in nodes if n["status"] == "running"]
        if not running_nodes:
            return

        payload_upstreams = []
        for node_id in running_nodes:
            cpu = per_node_cpu.get(node_id, 0.15)
            weight = max(1, min(10, round((1.05 - cpu) * 10)))
            payload_upstreams.append({"address": f"{node_id}:8000", "weight": weight})

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{settings.lb_control_url}/upstreams",
                    json={"upstreams": payload_upstreams},
                    headers={"X-Internal-Token": settings.api_internal_token},
                    timeout=3.0,
                )
                resp.raise_for_status()
        except Exception as exc:
            logger.warning("Failed to sync LB upstreams", extra={"error": str(exc)})

    def _spawn_docker_backend_sync(self, node_id: str) -> str:
        assert self._docker_client is not None
        container_name = f"acet-{node_id}"
        try:
            existing = self._docker_client.containers.get(container_name)
            if existing.status != "running":
                existing.start()
                return f"restarted:{container_name}"
            return f"already_running:{container_name}"
        except NotFound:
            pass

        template = self._docker_client.containers.get(settings.backend_template_container)
        image_tag = template.image.tags[0] if template.image.tags else template.image.id
        env_list = []
        for item in template.attrs.get("Config", {}).get("Env", []):
            if item.startswith("NODE_ID="):
                env_list.append(f"NODE_ID={node_id}")
            else:
                env_list.append(item)

        container = self._docker_client.containers.run(
            image=image_tag,
            name=container_name,
            hostname=node_id,
            detach=True,
            environment=env_list,
            labels={"com.acet.role": "backend", "com.acet.node_id": node_id},
            restart_policy={"Name": "unless-stopped"},
        )
        network = self._docker_client.networks.get(settings.docker_network_name)
        # Disconnect default bridge if attached, then connect to acet-network with alias
        try:
            default_net = self._docker_client.networks.get("bridge")
            default_net.disconnect(container)
        except Exception:
            pass
        network.connect(container, aliases=[node_id])
        return f"created:{container_name}"

    def _remove_docker_backend_sync(self, node_id: str) -> str:
        assert self._docker_client is not None
        container_name = f"acet-{node_id}"
        try:
            c = self._docker_client.containers.get(container_name)
            c.stop(timeout=5)
            c.remove()
            return f"removed:{container_name}"
        except NotFound:
            return f"not_found:{container_name}"

    async def execute_action(
        self,
        recommended_action: str,
        snap: ClusterMetricsSnapshot,
    ) -> Tuple[str, str]:
        """Execute autonomous action and return (executed_action, detail_message)."""
        now = time.monotonic()

        if recommended_action == "HEAL_NODE" and snap.down_nodes:
            if settings.orchestration_mode == "docker" and self._docker_client is not None:
                healed = []
                for node_id in snap.down_nodes:
                    try:
                        res = await asyncio.to_thread(self._spawn_docker_backend_sync, node_id)
                        healthy = await self._wait_for_node_health(node_id, timeout_sec=18.0)
                        healed.append(f"{node_id}({res},healthy={healthy})")
                    except Exception as exc:
                        healed.append(f"{node_id}(error={exc})")
                await self._sync_load_balancer(snap.per_node_cpu)
                return "HEAL_NODE", f"Self-healed backend nodes: {', '.join(healed)}"
            return "NOOP", "No Docker orchestrator available for node healing"

        if recommended_action == "SCALE_OUT":
            if (now - self._last_scale_ts) < settings.scale_cooldown_seconds:
                return "COOLDOWN_SKIPPED", "Scale-out deferred due to cooldown window"

            if settings.orchestration_mode == "docker" and self._docker_client is not None:
                nodes = await asyncio.to_thread(self._list_docker_backends_sync)
                existing_ids = {n["node_id"] for n in nodes if n["status"] == "running"}
                if len(existing_ids) >= settings.max_replicas:
                    return "NOOP", f"Already at max_replicas={settings.max_replicas}"

                next_node = None
                for idx in range(1, settings.max_replicas + 1):
                    candidate = f"backend-{idx}"
                    if candidate not in existing_ids:
                        next_node = candidate
                        break
                if not next_node:
                    return "NOOP", "No free replica slot"

                res = await asyncio.to_thread(self._spawn_docker_backend_sync, next_node)
                healthy = await self._wait_for_node_health(next_node, timeout_sec=20.0)
                if healthy:
                    await self._sync_load_balancer(snap.per_node_cpu)
                    self._last_scale_ts = now
                    return "SCALE_OUT", f"Scaled out {next_node} ({res}) and registered in Nginx LB"
                return "SCALE_OUT_FAILED", f"Spawned {next_node} but health check timed out"

            if settings.orchestration_mode == "kubernetes" and self._k8s_apps_api is not None:
                current = await self.get_active_node_count()
                target = min(settings.max_replicas, current + 1)
                if target > current:
                    await asyncio.to_thread(
                        self._k8s_apps_api.patch_namespaced_deployment_scale,
                        settings.k8s_deployment_name,
                        settings.k8s_namespace,
                        {"spec": {"replicas": target}},
                    )
                    self._last_scale_ts = now
                    return "SCALE_OUT", f"Patched K8s Deployment replicas {current} -> {target}"

        if recommended_action == "SCALE_IN":
            if (now - self._last_scale_ts) < settings.scale_cooldown_seconds:
                return "COOLDOWN_SKIPPED", "Scale-in deferred due to cooldown window"

            if settings.orchestration_mode == "docker" and self._docker_client is not None:
                nodes = await asyncio.to_thread(self._list_docker_backends_sync)
                scalable = [
                    n["node_id"]
                    for n in nodes
                    if n["status"] == "running" and n["node_id"] not in ("backend-1", "backend-2", "backend-3")
                ]
                if not scalable:
                    return "NOOP", "Baseline 3 replicas retained"

                victim = sorted(scalable)[-1]
                # Drain from Nginx LB first for zero-downtime scale-in
                filtered_cpu = {k: v for k, v in snap.per_node_cpu.items() if k != victim}
                remaining = [n for n in nodes if n["status"] == "running" and n["node_id"] != victim]
                if remaining:
                    async with httpx.AsyncClient() as client:
                        await client.post(
                            f"{settings.lb_control_url}/upstreams",
                            json={
                                "upstreams": [
                                    {"address": f"{n['node_id']}:8000", "weight": 2}
                                    for n in remaining
                                ]
                            },
                            headers={"X-Internal-Token": settings.api_internal_token},
                            timeout=3.0,
                        )
                await asyncio.sleep(2.0)
                res = await asyncio.to_thread(self._remove_docker_backend_sync, victim)
                await self._sync_load_balancer(filtered_cpu)
                self._last_scale_ts = now
                return "SCALE_IN", f"Gracefully drained and removed {victim} ({res})"

            if settings.orchestration_mode == "kubernetes" and self._k8s_apps_api is not None:
                current = await self.get_active_node_count()
                target = max(settings.min_replicas, current - 1)
                if target < current:
                    await asyncio.to_thread(
                        self._k8s_apps_api.patch_namespaced_deployment_scale,
                        settings.k8s_deployment_name,
                        settings.k8s_namespace,
                        {"spec": {"replicas": target}},
                    )
                    self._last_scale_ts = now
                    return "SCALE_IN", f"Scaled down K8s Deployment replicas {current} -> {target}"

        if recommended_action == "REBALANCE_WEIGHTS":
            await self._sync_load_balancer(snap.per_node_cpu)
            return "REBALANCE_WEIGHTS", "Updated Nginx upstream weights inversely to node CPU load"

        return "NOOP", "No orchestration mutation required"
