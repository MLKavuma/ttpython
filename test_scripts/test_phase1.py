#!/usr/bin/env python3
"""
Phase 1 Integration Test for Multi-Application TTPython

Tests the three Phase 1 components:
1. Multi-Graph RuntimeManager Extension
2. UnifiedPlacementGraph
3. Stub CoordinationWrapper

This script:
- Compiles two simple applications
- Creates mock ensembles
- Tests UnifiedPlacementGraph construction
- Tests CoordinationWrapper
- Verifies the complete Phase 1 infrastructure
"""

import os
import sys

# Add ticktalkpython to path if needed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.Graph import TTGraph
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph, PlacementNode
from ticktalkpython.CoordinationWrapper import CoordinationWrapper
from ticktalkpython.PlacementUtils import (
    check_sq_constraints,
    get_compatible_ensembles,
    extract_dependencies,
    prefix_sq_name
)


# Mock TTEnsembleInfo for testing
class MockEnsembleInfo:
    """Mock ensemble for testing without full runtime setup"""
    
    def __init__(self, name, components=None):
        self.name = name
        self.components = components or {}
        self.address = f"mock://{name}"
    
    def __repr__(self):
        return f"MockEnsemble({self.name})"


def test_placement_utils():
    """Test PlacementUtils helper functions"""
    print("\n=== Testing PlacementUtils ===")
    
    # Test prefix_sq_name
    prefixed = prefix_sq_name("app1", "sensor_read")
    assert prefixed == "app1_sensor_read", f"Expected 'app1_sensor_read', got '{prefixed}'"
    print("✓ prefix_sq_name works")
    
    # Note: Other PlacementUtils functions need actual SQ/graph objects
    # which we'll test in integration tests
    
    print("✓ PlacementUtils tests passed")


def test_unified_graph_construction():
    """Test UnifiedPlacementGraph builds nodes and edges correctly"""
    print("\n=== Testing UnifiedPlacementGraph Construction ===")
    
    # Compile two simple applications
    print("Compiling streaming_merge.py...")
    graph1 = TTCompile("examples/streaming_merge.py")
    assert isinstance(graph1, TTGraph), "Failed to compile graph1"
    print(f"  Graph1: {len(graph1.sqs)} SQs")
    
    print("Compiling streaming_merge.py again (as second app)...")
    graph2 = TTCompile("examples/streaming_merge.py")
    assert isinstance(graph2, TTGraph), "Failed to compile graph2"
    print(f"  Graph2: {len(graph2.sqs)} SQs")
    
    # Create mock ensembles
    ensembles = {
        "device1": MockEnsembleInfo("device1"),
        "device2": MockEnsembleInfo("device2"),
    }
    print(f"Created {len(ensembles)} mock ensembles")
    
    # Create applications dict
    applications = {
        "app1": {
            'graph': graph1,
            'priority': 10
        },
        "app2": {
            'graph': graph2,
            'priority': 5
        }
    }
    print(f"Created {len(applications)} applications")
    
    # Build unified placement graph
    print("\nBuilding UnifiedPlacementGraph...")
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    
    # Verify nodes were created
    assert len(unified_graph.nodes) > 0, "No nodes created!"
    print(f"✓ Created {len(unified_graph.nodes)} placement nodes")
    
    # Verify edges were created
    assert len(unified_graph.edges) > 0, "No edges created!"
    print(f"✓ Created {len(unified_graph.edges)} dependency edges")
    
    # Verify nodes are PlacementNode objects
    assert all(isinstance(node, PlacementNode) for node in unified_graph.nodes), \
        "Not all nodes are PlacementNode objects"
    print("✓ All nodes are PlacementNode objects")
    
    # Verify edges have correct format (src, dst, symbol)
    for edge in unified_graph.edges:
        assert len(edge) == 3, f"Edge should be 3-tuple, got {len(edge)}"
        assert isinstance(edge[0], PlacementNode), "Edge source not PlacementNode"
        assert isinstance(edge[1], PlacementNode), "Edge dest not PlacementNode"
        assert isinstance(edge[2], str), "Edge symbol not string"
    print("✓ All edges have correct format (src, dst, symbol)")
    
    # Verify per-application breakdown
    app1_nodes = unified_graph.get_nodes_for_app("app1")
    app2_nodes = unified_graph.get_nodes_for_app("app2")
    assert len(app1_nodes) > 0, "No nodes for app1"
    assert len(app2_nodes) > 0, "No nodes for app2"
    print(f"✓ app1: {len(app1_nodes)} nodes")
    print(f"✓ app2: {len(app2_nodes)} nodes")
    
    # Print summary
    print("\n" + unified_graph.summary())
    
    print("\n✓ UnifiedPlacementGraph construction tests passed")
    return unified_graph, ensembles


def test_coordination_wrapper(unified_graph, ensembles):
    """Test CoordinationWrapper returns correct mapping"""
    print("\n=== Testing CoordinationWrapper ===")
    
    # Create coordination wrapper
    wrapper = CoordinationWrapper()
    print("✓ CoordinationWrapper instantiated")
    
    # Call coordinate method
    print("Calling coordinate()...")
    mapping = wrapper.coordinate(unified_graph, ensembles)
    
    # Verify mapping structure
    assert isinstance(mapping, dict), "Mapping should be dict"
    print(f"✓ Returned mapping dict with {len(mapping)} applications")
    
    # Verify each application has a mapping
    for app_id in unified_graph.applications.keys():
        assert app_id in mapping, f"Missing mapping for {app_id}"
        app_mapping = mapping[app_id]
        assert isinstance(app_mapping, dict), f"Mapping for {app_id} not dict"
        print(f"✓ {app_id}: {len(app_mapping)} SQs mapped")
    
    # Verify each SQ is mapped to an ensemble
    for app_id, app_mapping in mapping.items():
        for sq_name, ensemble_name in app_mapping.items():
            assert isinstance(sq_name, str), "SQ name should be string"
            assert isinstance(ensemble_name, str), "Ensemble name should be string"
            print(f"  {app_id}.{sq_name} -> {ensemble_name}")
    
    print("\n✓ CoordinationWrapper tests passed")
    return mapping


def test_dependency_extraction():
    """Test dependency extraction from graphs"""
    print("\n=== Testing Dependency Extraction ===")
    
    # Compile a graph with known dependencies
    print("Compiling streaming_merge.py for dependency testing...")
    graph = TTCompile("examples/streaming_merge.py")
    
    # Extract dependencies
    from ticktalkpython.PlacementUtils import extract_dependencies
    dependencies = extract_dependencies(graph)
    
    print(f"✓ Extracted {len(dependencies)} dependencies")
    
    # Verify dependency format
    for src, dst, symbol in dependencies:
        print(f"  {src.sq_name} -> {dst.sq_name} (via '{symbol}')")
        assert hasattr(src, 'sq_name'), "Source should be TTSQ"
        assert hasattr(dst, 'sq_name'), "Dest should be TTSQ"
        assert isinstance(symbol, str), "Symbol should be string"
    
    print("✓ Dependency extraction tests passed")


def run_all_tests():
    """Run all Phase 1 tests"""
    print("=" * 60)
    print("PHASE 1 INTEGRATION TEST")
    print("=" * 60)
    
    try:
        # Test 1: PlacementUtils
        test_placement_utils()
        
        # Test 2: Dependency extraction
        test_dependency_extraction()
        
        # Test 3: UnifiedPlacementGraph construction
        unified_graph, ensembles = test_unified_graph_construction()
        
        # Test 4: CoordinationWrapper
        mapping = test_coordination_wrapper(unified_graph, ensembles)
        
        # All tests passed
        print("\n" + "=" * 60)
        print("✓ ALL PHASE 1 TESTS PASSED!")
        print("=" * 60)
        print("\nPhase 1 components are working correctly:")
        print("  ✓ PlacementUtils helper functions")
        print("  ✓ UnifiedPlacementGraph construction")
        print("  ✓ CoordinationWrapper coordination")
        print("\nReady for Phase 2 implementation!")
        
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