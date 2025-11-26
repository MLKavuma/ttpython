#!/usr/bin/env python3
"""
Feature Inspector - Display current capabilities and missing features

This script inspects and displays:
1. TTGraph structure (SQs, dependencies, constraints)
2. UnifiedPlacementGraph structure (nodes, edges, costs)
3. Ensemble/Device information
4. What we have vs what we need for objective modeling

Run this to understand current system capabilities and gaps.
"""

import os
import sys
import json
from pprint import pformat

# Add ticktalkpython to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.Graph import TTGraph
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph, PlacementNode


# Mock ensemble for testing
class MockEnsembleInfo:
    def __init__(self, name, components=None):
        self.name = name
        self.components = components or {}
        self.address = f"mock://{name}"


def print_header(title):
    """Print formatted section header."""
    print("\n" + "="*80)
    print(f"  {title}")
    print("="*80)


def print_subheader(title):
    """Print formatted subsection header."""
    print(f"\n--- {title} ---")


def inspect_sq(sq, index):
    """Inspect and display all attributes of a single SQ."""
    print(f"\n[SQ {index}] {sq.sq_name}")
    print("  " + "-"*70)
    
    # Core attributes
    print(f"  Type: {sq.__class__.__name__}")
    print(f"  SQ Name: {sq.sq_name}")
    print(f"  Is Streaming: {sq.is_streaming}")
    print(f"  Firing Rule: {sq.firing_rule_type}")
    
    # Constraints (device requirements)
    if hasattr(sq, 'constraints') and sq.constraints:
        print(f"  Constraints: {sq.constraints}")
    else:
        print(f"  Constraints: None (can run on any device)")
    
    # Ports (inputs/outputs)
    if hasattr(sq, 'get_ipps'):
        ipps = sq.get_ipps()
        print(f"  Input Ports (IPPs): {len(ipps)}")
        for i, ipp in enumerate(ipps):
            print(f"    [{i}] {ipp.data_name}")
    
    if hasattr(sq, 'get_opps'):
        opps = sq.get_opps()
        print(f"  Output Ports (OPPs): {len(opps)}")
        for i, opp in enumerate(opps):
            print(f"    [{i}] {opp.data_name}")
    
    # What's MISSING for objective modeling
    print(f"\n  ❌ MISSING for Objective Modeling:")
    print(f"     - Execution time estimate (how long this SQ takes)")
    print(f"     - Computational complexity (FLOPs, memory usage)")
    print(f"     - Output data size (bytes produced)")
    print(f"     - Deadline requirements (if real-time)")


def inspect_ttgraph(graph, app_name="Application"):
    """Inspect complete TTGraph structure."""
    print_header(f"TTGraph Structure: {app_name}")
    
    print(f"\nTotal SQs: {len(graph.sqs)}")
    print(f"Graph Type: {graph.__class__.__name__}")
    
    # Inspect each SQ
    print_subheader("SQs (Scheduling Quanta)")
    for i, sq in enumerate(graph.sqs):
        inspect_sq(sq, i)
    
    # Dependencies
    print_subheader("Dependencies (Dataflow)")
    ipp_to_sq = graph.get_ipp_to_sq_dict()
    
    dep_count = 0
    for src_sq in graph.sqs:
        for opp in src_sq.get_opps():
            symbol = opp.data_name
            if symbol in ipp_to_sq:
                for dst_sq, port_num in ipp_to_sq[symbol]:
                    print(f"  {src_sq.sq_name} --> {dst_sq.sq_name} (via '{symbol}')")
                    dep_count += 1
    
    if dep_count == 0:
        print("  (No internal dependencies - single SQ or external I/O)")
    
    print(f"\nTotal Dependencies: {dep_count}")
    
    # Constraints summary
    print_subheader("Constraint Summary")
    constrained_sqs = [sq for sq in graph.sqs if hasattr(sq, 'constraints') and sq.constraints]
    print(f"  SQs with constraints: {len(constrained_sqs)}/{len(graph.sqs)}")
    if constrained_sqs:
        for sq in constrained_sqs:
            print(f"    {sq.sq_name}: {sq.constraints}")
    
    # Streaming summary
    streaming_sqs = [sq for sq in graph.sqs if sq.is_streaming]
    print(f"\n  Streaming SQs: {len(streaming_sqs)}/{len(graph.sqs)}")
    if streaming_sqs:
        for sq in streaming_sqs:
            print(f"    {sq.sq_name}")
    
    # What graphs provide
    print_subheader("What TTGraph Provides")
    print("  ✅ SQ structure and types")
    print("  ✅ Dataflow dependencies")
    print("  ✅ Device constraints")
    print("  ✅ Streaming flags")
    print("  ✅ Firing rules (timing)")
    print("  ✅ Input/output port types")
    
    print_subheader("What TTGraph is MISSING")
    print("  ❌ Execution time per SQ")
    print("  ❌ Computational cost (FLOPs)")
    print("  ❌ Memory requirements")
    print("  ❌ Data sizes on edges")
    print("  ❌ Deadline specifications")
    print("  ❌ Energy consumption estimates")


def inspect_placement_node(node, index):
    """Inspect a single placement node."""
    print(f"\n[Node {index}] {node.sq_id} @ {node.device}")
    print(f"  SQ Name: {node.sq.sq_name}")
    print(f"  Device: {node.device}")
    print(f"  App ID: {node.app_id}")
    print(f"  Unique ID: {node.sq_id}")
    
    # What's present
    print(f"\n  ✅ What we have:")
    print(f"     - SQ reference (full TTSQ object)")
    print(f"     - Device assignment")
    print(f"     - Application ownership")
    
    # What's missing
    print(f"\n  ❌ MISSING for Objective Modeling:")
    print(f"     - execution_time: Time to run this SQ on this device")
    print(f"     - energy_cost: Energy to run this SQ on this device")
    print(f"     - memory_required: RAM needed")
    print(f"     - cpu_utilization: % of CPU used")


def inspect_unified_graph(unified_graph):
    """Inspect UnifiedPlacementGraph structure."""
    print_header("UnifiedPlacementGraph Structure")
    
    print(f"\nApplications: {len(unified_graph.applications)}")
    print(f"Devices: {len(unified_graph.ensembles)}")
    print(f"Total Placement Nodes: {len(unified_graph.nodes)}")
    print(f"Total Dependency Edges: {len(unified_graph.edges)}")
    
    # Per-app breakdown
    print_subheader("Per-Application Breakdown")
    for app_id, app_data in unified_graph.applications.items():
        nodes = unified_graph.get_nodes_for_app(app_id)
        edges = unified_graph.get_edges_for_app(app_id)
        priority = app_data['priority']
        print(f"\n  {app_id}:")
        print(f"    Priority: {priority}")
        print(f"    Nodes (placement options): {len(nodes)}")
        print(f"    Edges (dependencies): {len(edges)}")
    
    # Sample nodes
    print_subheader("Sample Placement Nodes (first 3)")
    for i, node in enumerate(unified_graph.nodes[:3]):
        inspect_placement_node(node, i)
    
    if len(unified_graph.nodes) > 3:
        print(f"\n  ... and {len(unified_graph.nodes) - 3} more nodes")
    
    # Sample edges
    print_subheader("Sample Dependency Edges (first 5)")
    for i, (src_node, dst_node, symbol) in enumerate(unified_graph.edges[:5]):
        print(f"\n[Edge {i}] {src_node.sq_id} --> {dst_node.sq_id}")
        print(f"  Via symbol: '{symbol}'")
        print(f"  Source device: {src_node.device}")
        print(f"  Dest device: {dst_node.device}")
        
        # Communication cost analysis
        if src_node.device == dst_node.device:
            print(f"  Communication: LOCAL (same device)")
        else:
            print(f"  Communication: NETWORK (cross-device)")
        
        # What's missing
        print(f"\n  ❌ MISSING for Objective Modeling:")
        print(f"     - latency: Time delay for data transfer")
        print(f"     - bandwidth: Network bandwidth required")
        print(f"     - data_size: Bytes transferred")
        print(f"     - energy_cost: Energy for communication")
    
    if len(unified_graph.edges) > 5:
        print(f"\n  ... and {len(unified_graph.edges) - 5} more edges")
    
    # What unified graph provides
    print_subheader("What UnifiedPlacementGraph Provides")
    print("  ✅ All feasible (SQ, Device, App) placements")
    print("  ✅ Complete dependency mesh")
    print("  ✅ Per-app isolation")
    print("  ✅ Device compatibility checking")
    print("  ✅ Constraint satisfaction")
    
    print_subheader("What UnifiedPlacementGraph is MISSING")
    print("  ❌ Execution costs on nodes")
    print("  ❌ Communication costs on edges")
    print("  ❌ No way to calculate makespan")
    print("  ❌ No way to calculate energy")
    print("  ❌ No way to calculate throughput")


def inspect_ensemble(ensemble, index):
    """Inspect a single ensemble/device."""
    print(f"\n[Device {index}] {ensemble.name}")
    print(f"  Name: {ensemble.name}")
    print(f"  Address: {ensemble.address}")
    print(f"  Components: {ensemble.components}")
    
    # What real ensembles might have (not in mock)
    print(f"\n  ✅ What real TTEnsembleInfo provides:")
    print(f"     - Device name and address")
    print(f"     - Component inventory (sensors, etc)")
    
    # What's missing
    print(f"\n  ❌ MISSING for Objective Modeling:")
    print(f"     - cpu_speed: Processing capability (GHz, MIPS)")
    print(f"     - memory_size: Available RAM (bytes)")
    print(f"     - power_idle: Idle power consumption (watts)")
    print(f"     - power_active: Active power consumption (watts)")
    print(f"     - network_connections: Links to other devices")
    print(f"     - bandwidth_matrix: Network bandwidth to each device")
    print(f"     - latency_matrix: Network latency to each device")


def inspect_device_network(ensembles):
    """Inspect device/ensemble network."""
    print_header("Device Network")
    
    print(f"\nTotal Devices: {len(ensembles)}")
    
    # List all devices
    print_subheader("Available Devices")
    for i, (name, ensemble) in enumerate(ensembles.items()):
        inspect_ensemble(ensemble, i)
    
    # Network topology (missing)
    print_subheader("Network Topology")
    print("  ❌ MISSING: No network topology information")
    print("     Need: Graph of device connections")
    print("     Need: Bandwidth between each pair of devices")
    print("     Need: Latency between each pair of devices")
    print("\n  Example of what we need:")
    print("     device1 <--[100 Mbps, 5ms]--> device2")
    print("     device1 <--[1 Gbps, 1ms]----> device3")
    print("     device2 <--[100 Mbps, 10ms]-> device3")


def generate_summary():
    """Generate summary of current capabilities vs needs."""
    print_header("SUMMARY: Current Features vs Objective Modeling Needs")
    
    print("\n" + "▓"*80)
    print("  WHAT WE HAVE (Infrastructure)")
    print("▓"*80)
    
    print("\n✅ TTGraph Structure:")
    print("   - SQ definitions with types and constraints")
    print("   - Dataflow dependencies between SQs")
    print("   - Streaming flags and firing rules")
    print("   - Input/output port specifications")
    
    print("\n✅ UnifiedPlacementGraph:")
    print("   - All feasible (SQ, Device, App) placements")
    print("   - Complete dependency edges with symbols")
    print("   - Multi-application support")
    print("   - Constraint satisfaction")
    
    print("\n✅ Device Information:")
    print("   - Device names and addresses")
    print("   - Basic component inventory")
    
    print("\n✅ Coordinators:")
    print("   - Heuristic-based placement strategies")
    print("   - Concurrent placement with priorities")
    print("   - Conflict resolution")
    
    print("\n\n" + "▓"*80)
    print("  WHAT WE NEED (Objective Modeling)")
    print("▓"*80)
    
    print("\n❌ SQ Execution Costs:")
    print("   - execution_time[sq, device]: How long each SQ takes on each device")
    print("   - energy_cost[sq, device]: Energy consumed per SQ-device pair")
    print("   - memory_required[sq]: RAM needed by each SQ")
    print("   - cpu_utilization[sq]: Processing intensity")
    
    print("\n❌ Communication Costs:")
    print("   - latency[device_a, device_b]: Network delay between devices")
    print("   - bandwidth[device_a, device_b]: Network capacity")
    print("   - data_size[symbol]: Bytes transferred per dependency")
    print("   - energy_cost[transfer]: Energy for communication")
    
    print("\n❌ Device Performance Profiles:")
    print("   - cpu_speed: Processing capability (GHz, MIPS)")
    print("   - power_idle: Idle power (watts)")
    print("   - power_active: Active power (watts)")
    print("   - network_topology: Connections between devices")
    
    print("\n❌ Objective Functions:")
    print("   - calculate_makespan(mapping): Total execution time")
    print("   - calculate_energy(mapping): Total energy consumption")
    print("   - calculate_throughput(mapping): Data processing rate")
    print("   - calculate_deadline_slack(mapping): Deadline satisfaction margin")
    
    print("\n\n" + "▓"*80)
    print("  BOTTOM LINE")
    print("▓"*80)
    
    print("\n📊 Current Status:")
    print("   ✅ Infrastructure: COMPLETE (Phases 1-3)")
    print("   ❌ Quantitative Modeling: NOT IMPLEMENTED")
    
    print("\n🎯 What This Means:")
    print("   - We can PLACE applications on devices")
    print("   - We CANNOT measure if placement is good or bad")
    print("   - We CANNOT compare coordinator strategies quantitatively")
    print("   - We CANNOT optimize for specific objectives")
    
    print("\n🚀 Next Phase Needed:")
    print("   Phase 4: Add cost models and objective functions")
    print("   - Add execution time/energy estimates to nodes")
    print("   - Add communication costs to edges")
    print("   - Implement makespan/energy/throughput calculators")
    print("   - Modify coordinators to optimize objectives")


def main():
    """Main inspection routine."""
    print("="*80)
    print("  TTPython Feature Inspector")
    print("  Analyzing Current Capabilities and Missing Features")
    print("="*80)
    
    # Compile a sample application
    print("\n[Compiling sample application: streaming_merge.py]")
    graph = TTCompile("examples/streaming_merge.py")
    print(f"✓ Compilation successful: {len(graph.sqs)} SQs")
    
    # Create mock ensembles
    ensembles = {
        "device1": MockEnsembleInfo("device1", {"camera": True}),
        "device2": MockEnsembleInfo("device2", {"gpu": True}),
        "device3": MockEnsembleInfo("device3", {"cpu": "fast"}),
    }
    
    # Create applications
    applications = {
        "app1": {'graph': graph, 'priority': 10}
    }
    
    # Build unified graph
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    
    # Inspect everything
    inspect_ttgraph(graph, "streaming_merge.py")
    inspect_unified_graph(unified_graph)
    inspect_device_network(ensembles)
    generate_summary()
    
    print("\n" + "="*80)
    print("  Inspection Complete")
    print("="*80)
    print("\nUse this information to understand what Phase 4 needs to add.")
    print("Key insight: We have the STRUCTURE but not the COSTS.\n")


if __name__ == "__main__":
    main()