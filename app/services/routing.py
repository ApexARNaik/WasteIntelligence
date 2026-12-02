"""Graph-based shortest-path routing (Dijkstra) over the fictional city road network."""

import heapq
import math

from app.config import RoadNetworkConfig
from app.schemas import RouteWaypoint


class RoadGraph:
    """Undirected weighted graph built from virtual road intersections."""

    def __init__(self, network: RoadNetworkConfig) -> None:
        self.nodes = network.nodes
        self.adjacency: dict[str, list[tuple[str, float]]] = {
            node_id: [] for node_id in network.nodes
        }
        for u, v in network.edges:
            if u not in network.nodes or v not in network.nodes:
                raise ValueError(f"Road edge references unknown node: {(u, v)}")
            nu = network.nodes[u]
            nv = network.nodes[v]
            dist = math.hypot(nv.x - nu.x, nv.y - nu.y)
            self.adjacency[u].append((v, dist))
            self.adjacency[v].append((u, dist))

    def nearest_node_id(self, x: float, y: float) -> str:
        """Return the closest graph node to (x, y)."""
        best_id = ""
        best_dist = float("inf")
        for node_id, node in self.nodes.items():
            d = math.hypot(node.x - x, node.y - y)
            if d < best_dist:
                best_dist = d
                best_id = node_id
        return best_id

    def shortest_path(
        self, start_node: str, end_node: str
    ) -> tuple[list[RouteWaypoint], float]:
        """Compute shortest path waypoints and total Euclidean distance using Dijkstra."""
        if start_node not in self.nodes:
            raise ValueError(f"Unknown start node: {start_node}")
        if end_node not in self.nodes:
            raise ValueError(f"Unknown end node: {end_node}")

        if start_node == end_node:
            n = self.nodes[start_node]
            return [RouteWaypoint(node_id=start_node, x=n.x, y=n.y)], 0.0

        distances: dict[str, float] = {nid: float("inf") for nid in self.nodes}
        previous: dict[str, str | None] = {nid: None for nid in self.nodes}
        distances[start_node] = 0.0
        pq: list[tuple[float, str]] = [(0.0, start_node)]

        while pq:
            curr_dist, curr = heapq.heappop(pq)
            if curr == end_node:
                break
            if curr_dist > distances[curr]:
                continue
            for neighbor, weight in self.adjacency[curr]:
                cand = curr_dist + weight
                if cand < distances[neighbor]:
                    distances[neighbor] = cand
                    previous[neighbor] = curr
                    heapq.heappush(pq, (cand, neighbor))

        if distances[end_node] == float("inf"):
            raise ValueError(f"No road path from {start_node} to {end_node}")

        path_ids: list[str] = []
        cursor: str | None = end_node
        while cursor is not None:
            path_ids.append(cursor)
            cursor = previous[cursor]
        path_ids.reverse()

        waypoints = [
            RouteWaypoint(
                node_id=nid,
                x=self.nodes[nid].x,
                y=self.nodes[nid].y,
            )
            for nid in path_ids
        ]
        return waypoints, round(distances[end_node], 2)
