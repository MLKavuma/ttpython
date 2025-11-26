#!/usr/bin/env python3
"""
Test Phase 4B (Refactored): 3-Layer Configuration System

Validates the new flexible, scalable configuration design.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
from ticktalkpython.DeviceProfile import initialize_profiles, get_profile_manager
from ticktalkpython.NetworkTopology import initialize_topology, get_network_topology
from ticktalkpython.QPFValidation import ensure_qpf_initialized

# After initialize_profiles and initialize_topology:
initialize_profiles("device_types.yaml", "deployment_camera.yaml")
initialize_topology("network_types.yaml", "deployment_camera.yaml")

# Add validation:
ensure_qpf_initialized()


class MockEnsembleInfo:
    def __init__(self, name):
        self.name = name
        self.components = {}
        self.address = f"mock://{name}"


def print_header(title):
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70)


def main():
    print("="*70)
    print("  Phase 4B: 3-Layer Configuration Test")
    print("="*70)
    
    # Initialize
    print("\n[Step 1] Loading 3-layer configuration...")
    initialize_profiles("device_types.yaml", "deployment.yaml")
    initialize_topology("network_types.yaml", "deployment.yaml")
    
    profile_mgr = get_profile_manager()
    topology = get_network_topology()
    
    print(f"✓ Loaded {len(profile_mgr.device_types)} device types")
    print(f"✓ Resolved {len(profile_mgr.profiles)} device instances")
    print(f"✓ Loaded {len(topology.network_types)} network types")
    print(f"✓ Resolved {len(topology.latency)//2} network links")
    
    # Compile
    print("\n[Step 2] Compiling application...")
    graph = TTCompile("examples/streaming_merge.py")
    print(f"✓ Compiled: {len(graph.sqs)} SQs")
    
    # Build unified graph
    print("\n[Step 3] Building UnifiedPlacementGraph...")
    ensembles = {
        "pi_kitchen": MockEnsembleInfo("pi_kitchen"),
        "pi_bedroom": MockEnsembleInfo("pi_bedroom"),
        "server_main": MockEnsembleInfo("server_main"),
    }
    
    applications = {"app": {'graph': graph, 'priority': 10}}
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    print(f"✓ Created: {len(unified_graph.nodes)} nodes")
    
    # Test placement
    print("\n[Step 4] Testing placements...")
    sq_names = [sq.sq_name for sq in graph.sqs]
    
    mapping_pi = {sq: "pi_kitchen" for sq in sq_names}
    mapping_server = {sq: "server_main" for sq in sq_names}
    
    makespan_pi = ObjectiveCalculator.calculate_makespan(mapping_pi, unified_graph)
    makespan_server = ObjectiveCalculator.calculate_makespan(mapping_server, unified_graph)
    
    print(f"  Pi makespan: {makespan_pi*1000:.3f} ms")
    print(f"  Server makespan: {makespan_server*1000:.3f} ms")
    
    if makespan_server < makespan_pi:
        speedup = makespan_pi / makespan_server
        print(f"\n✓ Server is {speedup:.2f}x faster (heterogeneity works!)")
    
    print("\n✓ Phase 4B Complete!")
    return 0


if __name__ == "__main__":
    sys.exit(main())