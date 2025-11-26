# Copyright 2021 Carnegie Mellon University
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
SmartMapper - Intelligent placement optimization with single and multi-app support.

Supports two modes:
1. Single-app mode: Optimizes placement for one application (original QPF)
2. Multi-app mode: Uses MultiAppMapper for coordinated multi-app placement

Usage:
    # Single-app
    mapper = SmartMapper(unified_graph, deployment_yaml)
    mapping = mapper.optimize(objective='makespan')
    
    # Multi-app
    mapper = SmartMapper(unified_graph, deployment_yaml, multi_app=True)
    mappings = mapper.optimize_multi_app(strategy='greedy_priority')
"""

from typing import Dict, List, Union
import yaml
import random
from collections import defaultdict
from typing import Dict, List, Set, Tuple, Optional

from .UnifiedGraph import UnifiedPlacementGraph, PlacementNode
from .ObjectiveCalculator import ObjectiveCalculator
from . import DebugLogger

logger = DebugLogger.get_logger('SmartMapper')


class SmartMapper:
    """
    Intelligent placement optimizer for single and multi-application scenarios.
    
    Single-app mode: Random search optimization for one application
    Multi-app mode: Delegates to MultiAppMapper for coordination
    """
    
    def __init__(self, unified_graph: UnifiedPlacementGraph, 
                 deployment_yaml: Optional[str] = None,
                 multi_app: Optional[bool] = None):
        """
        Initialize SmartMapper.
        
        :param unified_graph: UnifiedPlacementGraph
        :param deployment_yaml: Path to deployment YAML (for single-app filtering)
        :param multi_app: Force multi-app mode (auto-detects if None)
        """
        self.unified_graph = unified_graph
        self.calc = ObjectiveCalculator()
        
        # Auto-detect mode if not specified
        num_apps = len(unified_graph.applications)
        if multi_app is None:
            multi_app = (num_apps > 1)
        
        self.multi_app = multi_app
        
        if self.multi_app:
            logger.info(f"SmartMapper initialized in MULTI-APP mode ({num_apps} applications)")
            self._init_multi_app()
        else:
            logger.info(f"SmartMapper initialized in SINGLE-APP mode")
            if deployment_yaml:
                self._init_single_app(deployment_yaml)
            else:
                # Use all nodes if no deployment filtering
                self.filtered_nodes = unified_graph.nodes
                self.filtered_edges = unified_graph.edges
                logger.info(f"  {len(self.filtered_nodes)} placement options (no filtering)")
    
    def _init_single_app(self, deployment_yaml: str):
        """Initialize for single-app mode with deployment filtering."""
        self.active_ensemble_names = self._load_active_ensemble_names(deployment_yaml)
        self.filtered_nodes = self._filter_active_devices()
        self.filtered_edges = self._filter_active_edges()
        logger.info(f"  {len(self.filtered_nodes)} placement options after filtering")
    
    def _init_multi_app(self):
        """Initialize for multi-app mode."""
        # Import here to avoid circular dependency
        from .MultiAppMapper import MultiAppMapper
        self.multi_app_mapper = MultiAppMapper(self.unified_graph)
    
    def _load_active_ensemble_names(self, deployment_yaml: str) -> List[str]:
        """Load active device names from deployment YAML."""
        with open(deployment_yaml, 'r') as f:
            data = yaml.safe_load(f)
        names = [dev['id'] for dev in data.get('devices', [])]
        logger.debug(f"Active ensemble names: {names}")
        return names
    
    def _filter_active_devices(self) -> List[PlacementNode]:
        """Filter nodes to only active devices."""
        return [
            node for node in self.unified_graph.nodes
            if node.device in self.active_ensemble_names
        ]
    
    def _filter_active_edges(self):
        """Filter edges to only active nodes."""
        return [
            (src, dst, sym) for src, dst, sym in self.unified_graph.edges
            if src in self.filtered_nodes and dst in self.filtered_nodes
        ]
    
    # ========== SINGLE-APP OPTIMIZATION ==========
    
    def optimize(self, objective: str = "makespan", trials: int = 1000) -> Dict[str, str]:
        """
        Optimize placement for single application.
        
        Uses random search to find best placement according to objective.
        
        :param objective: 'makespan' or 'energy'
        :param trials: Number of random trials
        :return: Mapping {sq_name: device_name}
        """
        if self.multi_app:
            raise ValueError("Use optimize_multi_app() for multi-app mode")
        
        if not self.filtered_nodes:
            logger.error("No feasible placements — cannot optimize")
            return {}
        
        logger.info(f"Starting single-app optimization: {objective}, {trials} trials")
        
        best_mapping = None
        best_score = float('inf') if objective != "throughput" else float('-inf')
        
        for i in range(trials):
            mapping = self._random_valid_mapping()
            if not mapping:
                continue
            
            score = self._evaluate(mapping, objective)
            
            improve = (objective != "throughput" and score < best_score) or \
                      (objective == "throughput" and score > best_score)
            
            if improve:
                best_score = score
                best_mapping = mapping
            
            if (i + 1) % 200 == 0:
                logger.debug(f"  Trial {i+1}: best {objective} = {best_score:.6f}")
        
        logger.info(f"Optimization complete: best {objective} = {best_score:.6f}")
        return best_mapping or {}
    
    def _random_valid_mapping(self) -> Dict[str, str]:
        """Generate random valid mapping for single app."""
        if not self.filtered_nodes:
            logger.warning("No placement options — returning empty mapping")
            return {}
        
        mapping = {}
        sq_to_nodes = defaultdict(list)
        for node in self.filtered_nodes:
            sq_to_nodes[node.sq.sq_name].append(node)
        
        for sq_name, nodes in sq_to_nodes.items():
            chosen = random.choice(nodes)
            mapping[sq_name] = chosen.device
        
        return mapping
    
    def _evaluate(self, mapping: Dict[str, str], objective: str) -> float:
        """Evaluate single-app mapping."""
        if not mapping:
            return float('inf') if objective != "throughput" else float('-inf')
        
        if objective == "makespan":
            return self.calc.calculate_makespan(mapping, self.unified_graph)
        elif objective == "energy":
            return self.calc.calculate_energy(mapping, self.unified_graph)
        else:
            raise ValueError(f"Unknown objective: {objective}")
    
    # ========== MULTI-APP COORDINATION ==========
    
    def optimize_multi_app(self, strategy: str = 'greedy_priority', 
                          **kwargs) -> Dict[str, Dict[str, str]]:
        """
        Optimize placement for multiple applications.
        
        Delegates to MultiAppMapper with specified coordination strategy.
        
        :param strategy: Coordination strategy
            - 'greedy_priority': Priority-based sequential
            - 'global_optimal': Joint optimization
            - 'fair_share': Proportional allocation
        :param kwargs: Strategy-specific parameters
        :return: Multi-app mapping {app_id: {sq_name: device_name}}
        """
        if not self.multi_app:
            raise ValueError("Use optimize() for single-app mode")
        
        logger.info(f"Starting multi-app coordination with strategy: {strategy}")
        return self.multi_app_mapper.coordinate(strategy=strategy, **kwargs)
    
    def evaluate_multi_app(self, multi_app_mapping: Dict[str, Dict[str, str]]) -> Dict:
        """
        Evaluate multi-app mapping.
        
        :param multi_app_mapping: {app_id: {sq_name: device_name}}
        :return: Evaluation results
        """
        if not self.multi_app:
            raise ValueError("Only available in multi-app mode")
        
        return self.multi_app_mapper.evaluate(multi_app_mapping)