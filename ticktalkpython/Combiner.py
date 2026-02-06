# Copyright 2025 Carnegie Mellon University
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to
# deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
# sell copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.

"""
Combiner: SSPG-Based Multi-Application Graph Composition for TTPython

Combines N independently-compiled TTGraph objects into a single unified graph
using Synchronized Series-Parallel Graph (SSPG) unordered parallel composition.

Theoretical Foundation: Alur, Stanford, Watson (POPL 2023)
"A Robust Theory of Series Parallel Graphs"

Key Principle: Combine early, optimize globally, decompose for contention, execute unified.
"""

import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from collections import defaultdict
from copy import deepcopy
from enum import Enum


logger = logging.getLogger('Combiner')


class SSPGEdgeType(Enum):
    """SSPG edge labels: Γ = {seq, sl, sr, su, jl, jr, ju, sync}"""
    SEQ = 'seq'
    SL = 'sl'
    SR = 'sr'
    SU = 'su'
    JL = 'jl'
    JR = 'jr'
    JU = 'ju'
    SYNC = 'sync'
    INTERNAL = 'int'


@dataclass
class SyntheticPort:
    """Minimal port for synthetic SQs."""
    data_name: str
    is_streaming: bool = False


class SyntheticSQ:
    """
    Synthetic scheduling quantum for SSPG composition.
    Zero-WCET dummy nodes per Melani et al. (IEEE Trans. Computers 2015).
    """
    
    def __init__(self, sq_name: str, function_name: str, 
                 synthetic_type: str, connected_apps: List[str]):
        self.sq_name = sq_name
        self.function_name = function_name
        self.synthetic_type = synthetic_type
        self.connected_apps = connected_apps
        
        self.execution_time_estimates = {'default': 0.0}
        self.energy_cost_estimates = {'default': 0.0}
        self.memory_required = 0
        self.resource_requirements = {'compute_slots': 0, 'memory_mb': 0, 'exclusive': False}
        
        self._ipps: List[SyntheticPort] = []
        self._opps: List[SyntheticPort] = []
        self.constraints = []
        self.is_streaming = False
        self.firing_rule_type = None
        self.criticality = 'normal'
    
    def add_input_port(self, data_name: str):
        self._ipps.append(SyntheticPort(data_name=data_name))
    
    def add_output_port(self, data_name: str):
        self._opps.append(SyntheticPort(data_name=data_name))
    
    def get_ipps(self) -> List[SyntheticPort]:
        return self._ipps
    
    def get_opps(self) -> List[SyntheticPort]:
        return self._opps
    
    def __repr__(self):
        return f"SyntheticSQ({self.sq_name})"
    
    def __str__(self):
        return self.sq_name
    
    def __hash__(self):
        return hash(self.sq_name)
    
    def __eq__(self, other):
        if isinstance(other, SyntheticSQ):
            return self.sq_name == other.sq_name
        return False


class CombinedGraph:
    """
    Combined TTGraph via SSPG unordered parallel composition.
    
    Maintains TTGraph interface compatibility while exposing app boundaries
    for multitenancy decomposition.
    """
    
    def __init__(self, name: str, app_ids: List[str]):
        # TTGraph-compatible attributes
        self.graph_name = name
        self.sqs: List[Any] = []
        self.clock_dictionary: Dict = {}
        self.trigger_port_name = 'unified_trigger'
        self.source_vars: Dict[str, Any] = {}
        self.flattened_constraints: List = []
        self.deadline_requirements = None
        self.hyperperiod = None
        
        # Composition-specific attributes
        self.app_ids = app_ids
        self.super_trigger: Optional[SyntheticSQ] = None
        self.barrier_join: Optional[SyntheticSQ] = None
        self.super_result: Optional[SyntheticSQ] = None
        
        # Track subgraph structure (CRITICAL for multitenancy)
        self.subgraph_info: Dict[str, Dict] = {}
        
        # SSPG edge metadata
        self.sspg_edges: List[Dict] = []
        
        # App configurations (priority, hyperperiod, etc.)
        self.app_configs: Dict[str, Dict] = {}
    
    def get_ipp_to_sq_dict(self):
        """Generate input port to SQ mapping (TTGraph interface)."""
        ipp_to_sq = defaultdict(set)
        for sq in self.sqs:
            for port_num, ipp in enumerate(sq.get_ipps()):
                ipp_to_sq[ipp.data_name].add((sq, port_num))
        return ipp_to_sq
    
    def source_var_names(self):
        """Return source variables (TTGraph interface)."""
        return self.source_vars
    
    def set_flattened_constraints(self, constraints):
        """Set constraints (TTGraph interface)."""
        self.flattened_constraints = constraints
    
    # ==================== MULTITENANCY BRIDGE METHODS ====================
    
    def get_app_ids(self) -> List[str]:
        """Return list of application identifiers in this combined graph."""
        return self.app_ids
    
    def get_sqs_for_app(self, app_id: str) -> List[Any]:
        """Return all SQs belonging to a specific application (excluding synthetic)."""
        prefix = f"{app_id}__"
        return [sq for sq in self.sqs 
                if hasattr(sq, 'sq_name') and sq.sq_name.startswith(prefix)]
    
    def get_app_for_sq(self, sq_name: str) -> Optional[str]:
        """Extract app_id from a prefixed SQ name."""
        if '__' in sq_name:
            return sq_name.split('__', 1)[0]
        return None
    
    def get_original_sq_name(self, prefixed_name: str) -> str:
        """Extract original SQ name from prefixed name."""
        if '__' in prefixed_name:
            return prefixed_name.split('__', 1)[1]
        return prefixed_name
    
    def get_app_config(self, app_id: str) -> Dict:
        """
        Return app-level config for multitenancy calculations.
        
        :param app_id: Application identifier
        :return: Dict with priority, hyperperiod, graph reference, etc.
        """
        if app_id not in self.app_configs:
            # Build from subgraph_info
            info = self.subgraph_info.get(app_id, {})
            return {
                'app_id': app_id,
                'priority': info.get('priority', 0),
                'hyperperiod': info.get('hyperperiod', 100),
                'shareable': info.get('shareable', True),
                'criticality': info.get('criticality', 'normal'),
                'sq_count': info.get('sq_count', 0),
                'graph': self,  # Reference to combined graph
            }
        return self.app_configs[app_id]
    
    def decompose_mapping(self, flat_mapping: Dict[str, str]) -> Dict[str, Dict[str, str]]:
        """
        Convert flat mapping {prefixed_sq: device} to per-app format.
        
        This bridges CombinedGraph to the multitenancy infrastructure which
        expects {app_id: {sq_name: device}}.
        
        :param flat_mapping: Mapping from prefixed SQ names to devices
        :return: Per-app mapping dictionary
        """
        app_mappings = {app_id: {} for app_id in self.app_ids}
        
        for sq_name, device in flat_mapping.items():
            # Skip synthetic SQs
            if sq_name in ['SUPER_TRIGGER', 'BARRIER_JOIN', 'SUPER_RESULT']:
                continue
            
            app_id = self.get_app_for_sq(sq_name)
            if app_id and app_id in app_mappings:
                original_name = self.get_original_sq_name(sq_name)
                app_mappings[app_id][original_name] = device
        
        return app_mappings
    
    def build_app_configs_dict(self) -> Dict[str, Dict]:
        """
        Build app_configs dictionary for multitenancy calculations.
        
        :return: {app_id: {'graph': graph, 'priority': int, 'hyperperiod': int, ...}}
        """
        configs = {}
        for app_id in self.app_ids:
            info = self.subgraph_info.get(app_id, {})
            configs[app_id] = {
                'app_id': app_id,
                'graph': self._build_virtual_graph_for_app(app_id),
                'priority': info.get('priority', 0),
                'hyperperiod': info.get('hyperperiod', 100),
                'shareable': info.get('shareable', True),
                'criticality': info.get('criticality', 'normal'),
            }
        return configs
    
    def _build_virtual_graph_for_app(self, app_id: str):
        """
        Build a virtual graph-like object for an app's SQs.
        Used for multitenancy calculations that need per-app graph access.
        """
        class VirtualGraph:
            def __init__(self, sqs, hyperperiod):
                self.sqs = sqs
                self.hyperperiod = hyperperiod
        
        app_sqs = self.get_sqs_for_app(app_id)
        hyperperiod = self.subgraph_info.get(app_id, {}).get('hyperperiod', 100)
        return VirtualGraph(app_sqs, hyperperiod)
    
    def is_combined_graph(self) -> bool:
        """Return True to identify this as a CombinedGraph."""
        return True


# ============================================================================
# Graph Analysis
# ============================================================================

def _analyze_graph(graph, app_id: str) -> Dict[str, Any]:
    """Analyze a TTGraph to identify sources, sinks, and structure."""
    analysis = {
        'app_id': app_id,
        'graph_name': graph.graph_name,
        'sources': [],
        'sinks': [],
        'all_sqs': list(graph.sqs),
        'hyperperiod': getattr(graph, 'hyperperiod', 100),
        'priority': 0,
    }
    
    ipp_to_sq = graph.get_ipp_to_sq_dict()
    
    all_consumed = set()
    for sq in graph.sqs:
        for ipp in sq.get_ipps():
            all_consumed.add(ipp.data_name)
    
    # Handle source_vars as either dict or list
    if graph.source_vars:
        if isinstance(graph.source_vars, dict):
            source_vars = set(graph.source_vars.keys())
        elif isinstance(graph.source_vars, list):
            source_vars = set(graph.source_vars)
        else:
            source_vars = set()
    else:
        source_vars = set()
        
    trigger_port = getattr(graph, 'trigger_port_name', 'trigger')
    source_vars.add(trigger_port)
    
    for sq in graph.sqs:
        for ipp in sq.get_ipps():
            if ipp.data_name in source_vars:
                if sq not in analysis['sources']:
                    analysis['sources'].append(sq)
    
    for sq in graph.sqs:
        for opp in sq.get_opps():
            if opp.data_name not in all_consumed:
                if sq not in analysis['sinks']:
                    analysis['sinks'].append(sq)
    
    # Fallbacks
    if not analysis['sources'] and analysis['all_sqs']:
        analysis['sources'].append(analysis['all_sqs'][0])
    if not analysis['sinks'] and analysis['all_sqs']:
        analysis['sinks'].append(analysis['all_sqs'][-1])
    
    return analysis


# ============================================================================
# Main Combination Logic
# ============================================================================

def combine(*graphs, app_ids: Optional[List[str]] = None,
            priorities: Optional[List[int]] = None,
            combined_name: Optional[str] = None) -> CombinedGraph:
    """
    Combine multiple TTGraph objects using SSPG unordered parallel composition.
    
    :param graphs: Variable number of TTGraph objects from TTCompile
    :param app_ids: Optional application identifiers (auto-generated if None)
    :param priorities: Optional priorities per app (lower = higher priority)
    :param combined_name: Optional name for combined graph
    :return: CombinedGraph containing all applications
    """
    graphs = list(graphs)
    n = len(graphs)
    
    if n < 2:
        raise ValueError(f"At least 2 graphs required for composition, got {n}")
    
    if app_ids is None:
        app_ids = [f"app{i}" for i in range(n)]
    elif len(app_ids) != n:
        raise ValueError(f"Number of app_ids ({len(app_ids)}) must match graphs ({n})")
    
    if priorities is None:
        priorities = list(range(n))  # Default: first app has highest priority
    elif len(priorities) != n:
        raise ValueError(f"Number of priorities ({len(priorities)}) must match graphs ({n})")
    
    if combined_name is None:
        combined_name = f"combined_{'_'.join(app_ids)}"
    
    logger.info(f"Combining {n} graphs via SSPG unordered parallel composition")
    
    combined = CombinedGraph(combined_name, app_ids)
    
    # Step 1: Analyze all source graphs
    analyses = {}
    for graph, app_id, priority in zip(graphs, app_ids, priorities):
        analyses[app_id] = _analyze_graph(graph, app_id)
        analyses[app_id]['priority'] = priority
    
    # Step 2: Create SUPER_TRIGGER
    combined.super_trigger = SyntheticSQ(
        sq_name='SUPER_TRIGGER',
        function_name='SSPG_UNORDERED_SPLIT',
        synthetic_type='trigger',
        connected_apps=app_ids.copy()
    )
    combined.super_trigger.add_input_port('unified_trigger')
    combined.sqs.append(combined.super_trigger)
    combined.source_vars['unified_trigger'] = None
    
    # Step 3: Prefix and collect all SQs
    max_hyperperiod = 100
    for app_id, analysis in analyses.items():
        prefixed_sources = []
        prefixed_sinks = []
        
        if analysis['hyperperiod']:
            max_hyperperiod = max(max_hyperperiod, analysis['hyperperiod'])
        
        for sq in analysis['all_sqs']:
            prefixed_sq = deepcopy(sq)
            original_name = sq.sq_name
            prefixed_name = f"{app_id}__{original_name}"
            prefixed_sq.sq_name = prefixed_name
            
            for ipp in prefixed_sq.get_ipps():
                if hasattr(ipp, 'data_name'):
                    if ipp.data_name not in ['trigger', 'unified_trigger']:
                        ipp.data_name = f"{app_id}__{ipp.data_name}"
            
            for opp in prefixed_sq.get_opps():
                if hasattr(opp, 'data_name'):
                    opp.data_name = f"{app_id}__{opp.data_name}"
            
            combined.sqs.append(prefixed_sq)
            
            if sq in analysis['sources']:
                prefixed_sources.append(prefixed_sq)
            if sq in analysis['sinks']:
                prefixed_sinks.append(prefixed_sq)
        
        # Store subgraph info (CRITICAL for multitenancy)
        combined.subgraph_info[app_id] = {
            'sources': prefixed_sources,
            'sinks': prefixed_sinks,
            'sq_count': len(analysis['all_sqs']),
            'hyperperiod': analysis['hyperperiod'],
            'priority': analysis['priority'],
            'shareable': True,
            'criticality': 'normal',
        }
        
        # Add split edges
        for src_sq in prefixed_sources:
            edge_name = f"su__{app_id}__{src_sq.sq_name}"
            combined.super_trigger.add_output_port(edge_name)
            combined.sspg_edges.append({
                'type': SSPGEdgeType.SU,
                'source': combined.super_trigger.sq_name,
                'target': src_sq.sq_name,
                'symbol': edge_name,
                'app_id': app_id,
            })
    
    combined.hyperperiod = max_hyperperiod
    
    # Step 4: Create BARRIER_JOIN
    combined.barrier_join = SyntheticSQ(
        sq_name='BARRIER_JOIN',
        function_name='SSPG_WAIT_ALL',
        synthetic_type='join',
        connected_apps=app_ids.copy()
    )
    
    for app_id, info in combined.subgraph_info.items():
        for sink_sq in info['sinks']:
            edge_name = f"ju__{app_id}__{sink_sq.sq_name}"
            combined.barrier_join.add_input_port(edge_name)
            combined.sspg_edges.append({
                'type': SSPGEdgeType.JU,
                'source': sink_sq.sq_name,
                'target': combined.barrier_join.sq_name,
                'symbol': edge_name,
                'app_id': app_id,
            })
    
    combined.barrier_join.add_output_port('barrier_complete')
    combined.sqs.append(combined.barrier_join)
    
    # Step 5: Create SUPER_RESULT
    combined.super_result = SyntheticSQ(
        sq_name='SUPER_RESULT',
        function_name='SSPG_UNIFIED_SINK',
        synthetic_type='result',
        connected_apps=app_ids.copy()
    )
    combined.super_result.add_input_port('barrier_complete')
    combined.super_result.add_input_port('sync_edge')
    combined.super_result.add_output_port('unified_result')
    combined.sqs.append(combined.super_result)
    
    combined.sspg_edges.append({
        'type': SSPGEdgeType.SEQ,
        'source': combined.barrier_join.sq_name,
        'target': combined.super_result.sq_name,
        'symbol': 'barrier_complete',
        'app_id': None,
    })
    
    # Step 6: Create sync edge
    combined.super_trigger.add_output_port('sync_edge')
    combined.sspg_edges.append({
        'type': SSPGEdgeType.SYNC,
        'source': combined.super_trigger.sq_name,
        'target': combined.super_result.sq_name,
        'symbol': 'sync_edge',
        'app_id': None,
    })
    
    # Step 7: Merge clocks
    for graph, app_id in zip(graphs, app_ids):
        for clock_name, clock_spec in graph.clock_dictionary.items():
            prefixed_clock = f"{app_id}__{clock_name}"
            combined.clock_dictionary[prefixed_clock] = clock_spec
    
    # Step 8: Merge constraints
    for graph, app_id in zip(graphs, app_ids):
        for constraint in graph.flattened_constraints:
            prefixed_constraint = deepcopy(constraint)
            if hasattr(prefixed_constraint, 'name'):
                prefixed_constraint.name = f"{app_id}__{prefixed_constraint.name}"
            combined.flattened_constraints.append(prefixed_constraint)
    
    # Build app_configs for easy access
    for app_id in app_ids:
        combined.app_configs[app_id] = combined.get_app_config(app_id)
    
    logger.info(f"Combined graph '{combined_name}': {len(combined.sqs)} SQs, "
               f"hyperperiod={combined.hyperperiod}ms")
    
    return combined


def print_summary(combined: CombinedGraph):
    """Print summary of combined graph."""
    print("\n" + "=" * 70)
    print("SSPG Combined Graph Summary")
    print("=" * 70)
    print(f"Name: {combined.graph_name}")
    print(f"Applications: {', '.join(combined.app_ids)}")
    print(f"Total SQs: {len(combined.sqs)}")
    print(f"Unified Hyperperiod: {combined.hyperperiod}ms")
    print()
    
    print("Per-Application Breakdown:")
    for app_id, info in combined.subgraph_info.items():
        print(f"  {app_id} (priority={info.get('priority', 0)}):")
        print(f"    SQs: {info['sq_count']}")
        print(f"    Hyperperiod: {info.get('hyperperiod', 'N/A')}ms")
        print(f"    Sources: {[sq.sq_name for sq in info['sources']]}")
        print(f"    Sinks: {[sq.sq_name for sq in info['sinks']]}")
    print("=" * 70)