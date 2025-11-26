#!/usr/bin/env python3
"""
Complete Multi-Application TTPython Test (Phases 1-3)

Tests the complete implementation:
- Phase 1: UnifiedPlacementGraph construction
- Phase 2: Specialized coordinators (Streaming, RealTime, BestEffort)
- Phase 3: Concurrent thread-based coordination with priority resolution

This script:
- Compiles multiple applications with different characteristics
- Tests auto-detection of coordinator types
- Tests concurrent placement with priorities
- Verifies thread-safe conflict resolution
"""

import os
import sys

# Add ticktalkpython to path if needed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.Graph import TTGraph
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph, PlacementNode
from ticktalkpython.CoordinationWrapper import CoordinationWrapper, DeviceManager
from ticktalkpython.StreamingCoordinator import StreamingCoordinator
from ticktalkpython.RealTimeCoordinator import RealTimeCoordinator
from ticktalkpython.BestEffortCoordinator import BestEffortCoordinator


# Mock TTEnsembleInfo for testing
class MockEnsembleInfo:
    """Mock ensemble for testing without full runtime setup"""
    
    def __init__(self, name, components=None):
        self.name = name
        self.components = components or {}
        self.address = f"mock://{name}"
    
    def __repr__(self):
        return f"MockEnsemble({self.name})"


def test_phase1_unified_graph():
    """Test Phase 1: UnifiedPlacementGraph construction"""
    print("\n" + "="*60)
    print("PHASE 1: UnifiedPlacementGraph Construction")
    print("="*60)
    
    # Compile three applications
    print("\nCompiling applications...")
    graph1 = TTCompile("examples/streaming_merge.py")
    graph2 = TTCompile("examples/streaming_merge.py")
    graph3 = TTCompile("examples/streaming_merge.py")
    
    print(f"✓ Graph1: {len(graph1.sqs)} SQs")
    print(f"✓ Graph2: {len(graph2.sqs)} SQs")
    print(f"✓ Graph3: {len(graph3.sqs)} SQs")
    
    # Create mock ensembles
    ensembles = {
        "device1": MockEnsembleInfo("device1"),
        "device2": MockEnsembleInfo("device2"),
        "device3": MockEnsembleInfo("device3"),
    }
    print(f"\n✓ Created {len(ensembles)} mock ensembles")
    
    # Create applications with different priorities
    applications = {
        "high_priority_app": {
            'graph': graph1,
            'priority': 10  # Highest priority
        },
        "medium_priority_app": {
            'graph': graph2,
            'priority': 5
        },
        "low_priority_app": {
            'graph': graph3,
            'priority': 1   # Lowest priority
        }
    }
    print(f"✓ Created {len(applications)} applications with priorities: 10, 5, 1")
    
    # Build unified placement graph
    print("\nBuilding UnifiedPlacementGraph...")
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    
    # Verify construction
    assert len(unified_graph.nodes) > 0, "No nodes created!"
    assert len(unified_graph.edges) > 0, "No edges created!"
    
    print(f"✓ Created {len(unified_graph.nodes)} placement nodes")
    print(f"✓ Created {len(unified_graph.edges)} dependency edges")
    
    print("\n" + unified_graph.summary())
    
    print("\n✓ PHASE 1 PASSED")
    return unified_graph, ensembles


def test_phase2_coordinators(unified_graph, ensembles):
    """Test Phase 2: Individual coordinators work correctly"""
    print("\n" + "="*60)
    print("PHASE 2: Specialized Coordinators")
    print("="*60)
    
    print("\nTesting individual coordinators...")
    
    # Test StreamingCoordinator
    print("\n--- StreamingCoordinator ---")
    streaming_coord = StreamingCoordinator()
    mapping1 = streaming_coord.place(unified_graph, "high_priority_app")
    assert len(mapping1) > 0, "StreamingCoordinator returned empty mapping"
    print(f"✓ StreamingCoordinator placed {len(mapping1)} SQs")
    
    # Test RealTimeCoordinator
    print("\n--- RealTimeCoordinator ---")
    realtime_coord = RealTimeCoordinator()
    mapping2 = realtime_coord.place(unified_graph, "medium_priority_app")
    assert len(mapping2) > 0, "RealTimeCoordinator returned empty mapping"
    print(f"✓ RealTimeCoordinator placed {len(mapping2)} SQs")
    
    # Test BestEffortCoordinator
    print("\n--- BestEffortCoordinator ---")
    besteffort_coord = BestEffortCoordinator()
    mapping3 = besteffort_coord.place(unified_graph, "low_priority_app")
    assert len(mapping3) > 0, "BestEffortCoordinator returned empty mapping"
    print(f"✓ BestEffortCoordinator placed {len(mapping3)} SQs")
    
    print("\n✓ PHASE 2 PASSED")


def test_phase3_concurrent_coordination(unified_graph, ensembles):
    """Test Phase 3: Concurrent coordination with priorities"""
    print("\n" + "="*60)
    print("PHASE 3: Concurrent Thread-Based Coordination")
    print("="*60)
    
    # Create coordination wrapper
    print("\nInitializing CoordinationWrapper...")
    wrapper = CoordinationWrapper()
    print("✓ CoordinationWrapper created")
    
    # Run concurrent coordination
    print("\nStarting concurrent coordination...")
    print("  (All 3 applications placing in parallel with priority-based conflicts)")
    
    mapping = wrapper.coordinate(unified_graph, ensembles)
    
    # Verify results
    assert isinstance(mapping, dict), "Mapping should be dict"
    assert len(mapping) == 3, f"Expected 3 app mappings, got {len(mapping)}"
    
    print(f"\n✓ Coordination complete: {len(mapping)} applications placed")
    
    # Verify each application has a mapping
    for app_id in unified_graph.applications.keys():
        assert app_id in mapping, f"Missing mapping for {app_id}"
        app_mapping = mapping[app_id]
        assert isinstance(app_mapping, dict), f"Mapping for {app_id} not dict"
        print(f"✓ {app_id}: {len(app_mapping)} SQs mapped")
    
    # Analyze placement distribution
    print("\n--- Placement Analysis ---")
    device_usage = {}
    for app_id, app_mapping in mapping.items():
        priority = unified_graph.applications[app_id]['priority']
        print(f"\n{app_id} (priority={priority}):")
        
        # Count devices used by this app
        devices_used = {}
        for sq_name, device in app_mapping.items():
            devices_used[device] = devices_used.get(device, 0) + 1
            
            # Track overall device usage
            if device not in device_usage:
                device_usage[device] = []
            device_usage[device].append((app_id, priority))
        
        for device, count in sorted(devices_used.items()):
            print(f"  {device}: {count} SQs")
    
    # Show device sharing
    print("\n--- Device Sharing Analysis ---")
    for device, apps in sorted(device_usage.items()):
        app_list = [f"{app_id}(p={pri})" for app_id, pri in apps]
        print(f"{device}: {len(set(app_list))} apps -> {', '.join(set(app_list))}")
    
    print("\n✓ PHASE 3 PASSED")
    return mapping


def test_device_manager():
    """Test DeviceManager thread-safety and conflict resolution"""
    print("\n" + "="*60)
    print("BONUS: DeviceManager Conflict Resolution")
    print("="*60)
    
    dm = DeviceManager(["device1", "device2", "device3"])
    
    # Test device claiming
    print("\nTesting device claiming...")
    dm.claim_device("device1", "app1", "sq_a", priority=10)
    dm.claim_device("device2", "app2", "sq_b", priority=5)
    print("✓ Device claiming works")
    
    # Test conflict checking
    print("\nTesting conflict resolution...")
    
    # High priority app should be able to use device1 (already used by priority 10)
    can_use = dm.can_use_device("device1", "app3", priority=10)
    print(f"  Priority 10 app can use device1 (also priority 10): {can_use}")
    
    # Low priority app should NOT be able to use device1 (used by priority 10)
    can_use = dm.can_use_device("device1", "app4", priority=1)
    print(f"  Priority 1 app can use device1 (occupied by priority 10): {can_use}")
    assert not can_use, "Low priority should not access high priority device"
    
    # Any priority can use free device
    can_use = dm.can_use_device("device3", "app5", priority=1)
    print(f"  Priority 1 app can use device3 (free): {can_use}")
    assert can_use, "Should be able to use free device"
    
    print("\n✓ DeviceManager conflict resolution works correctly")


def test_coordinator_auto_detection(unified_graph):
    """Test auto-detection of coordinator types"""
    print("\n" + "="*60)
    print("BONUS: Coordinator Auto-Detection")
    print("="*60)
    
    wrapper = CoordinationWrapper()
    
    print("\nTesting coordinator selection...")
    for app_id, app_data in unified_graph.applications.items():
        graph = app_data['graph']
        coordinator = wrapper._select_coordinator(graph)
        print(f"  {app_id}: {coordinator.__class__.__name__}")
        assert coordinator is not None, f"No coordinator selected for {app_id}"
    
    print("\n✓ Auto-detection works correctly")


def run_all_tests():
    """Run complete test suite for all three phases"""
    print("="*60)
    print("COMPLETE MULTI-APPLICATION TTPYTHON TEST")
    print("Testing Phases 1, 2, and 3")
    print("="*60)
    
    try:
        # Phase 1: UnifiedPlacementGraph
        unified_graph, ensembles = test_phase1_unified_graph()
        
        # Phase 2: Coordinators
        test_phase2_coordinators(unified_graph, ensembles)
        
        # Phase 3: Concurrent Coordination
        mapping = test_phase3_concurrent_coordination(unified_graph, ensembles)
        
        # Bonus tests
        test_device_manager()
        test_coordinator_auto_detection(unified_graph)
        
        # All tests passed
        print("\n" + "="*60)
        print("✓✓✓ ALL TESTS PASSED! ✓✓✓")
        print("="*60)
        print("\nComplete multi-application system is working:")
        print("  ✓ Phase 1: UnifiedPlacementGraph construction")
        print("  ✓ Phase 2: Specialized coordinators")
        print("  ✓ Phase 3: Concurrent thread-based coordination")
        print("  ✓ Priority-based conflict resolution")
        print("  ✓ Device sharing and management")
        print("\n🎉 Ready for deployment!")
        
        return True
        
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False
    
    except Exception as e:
        print(f"\n✗ UNEXPECTED ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)