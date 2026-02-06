# Copyright 2025 TTPython Extensions - Runtime Adaptation Evaluation
#
# EventInjector - Injects controlled events into TTPython runtime for evaluation
#
# Supports four core scenarios:
# 1. Device failure - Simulates sudden device offline
# 2. Device recovery - Restarts previously failed device
# 3. False positive (glitch) - Temporarily disrupts heartbeats
# 4. New device integration - Adds device not in original deployment

import yaml
import time
import threading
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field


@dataclass
class AdaptationEvent:
    """Represents a single adaptation event."""
    time: float              # Seconds from start to trigger event
    event_type: str          # 'failure', 'recovery', 'glitch', 'new_device'
    device: str              # Target device ID
    duration: float = 0.0    # For glitch: how long to suppress heartbeats
    device_type: str = ''    # For new_device: hardware type from catalog


@dataclass
class AdaptationMetrics:
    """Metrics captured during adaptation evaluation."""
    scenario: str = ''
    baseline_makespan_ms: float = 0.0
    post_event_makespan_ms: float = 0.0
    makespan_degradation_pct: float = 0.0
    recovery_latency_ms: float = 0.0
    adaptation_events: int = 0
    false_positives: int = 0
    deadlines_met: int = 0
    deadlines_missed: int = 0
    steady_state_time_ms: float = 0.0
    event_timeline: List[Dict] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        return {
            'scenario': self.scenario,
            'baseline_makespan_ms': self.baseline_makespan_ms,
            'post_event_makespan_ms': self.post_event_makespan_ms,
            'makespan_degradation_pct': self.makespan_degradation_pct,
            'recovery_latency_ms': self.recovery_latency_ms,
            'adaptation_events': self.adaptation_events,
            'false_positives': self.false_positives,
            'deadlines_met': self.deadlines_met,
            'deadlines_missed': self.deadlines_missed,
            'steady_state_time_ms': self.steady_state_time_ms,
            'event_timeline': self.event_timeline
        }


class EventInjector:
    """
    Injects controlled events into TTPython runtime for adaptation evaluation.
    
    Works by manipulating RuntimeManager's device_states and connected_ensembles
    to simulate real-world failure scenarios in a reproducible way.
    """
    
    def __init__(self, runtime_manager, logger=None):
        """
        Initialize EventInjector with reference to RuntimeManager.
        
        :param runtime_manager: TTRuntimeManagerProcess instance
        :param logger: Optional logger instance
        """
        self.runtime_manager = runtime_manager
        self.logger = logger or self._create_default_logger()
        
        self.events: List[AdaptationEvent] = []
        self.metrics = AdaptationMetrics()
        self.start_time: float = 0.0
        self.event_threads: List[threading.Thread] = []
        
        # Hooks for capturing adaptation events
        self._original_update_state = None
        self._original_redistribute = None
        self._hooks_installed = False
        
        # State tracking
        self.suppressed_heartbeats: Dict[str, float] = {}  # device -> end_time
        self.injected_failures: List[str] = []
        self.recovered_devices: List[str] = []
        self.new_devices: List[str] = []
    
    def _create_default_logger(self):
        """Create a simple logger if none provided."""
        import logging
        logger = logging.getLogger('EventInjector')
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter(
                '%(name)s:%(levelname)s:: %(message)s'))
            logger.addHandler(handler)
        return logger
    
    def load_events(self, events_file: str):
        """
        Load event schedule from YAML file.
        
        :param events_file: Path to events YAML file
        """
        with open(events_file, 'r') as f:
            config = yaml.safe_load(f)
        
        self.metrics.scenario = config.get('scenario', 'unknown')
        
        self.events = []
        for event_def in config.get('events', []):
            event = AdaptationEvent(
                time=event_def['time'],
                event_type=event_def['type'],
                device=event_def['device'],
                duration=event_def.get('duration', 0.0),
                device_type=event_def.get('device_type', '')
            )
            self.events.append(event)
        
        self.logger.info(f"Loaded {len(self.events)} events for scenario: {self.metrics.scenario}")
    
    def install_hooks(self):
        """Install hooks into RuntimeManager to capture adaptation events."""
        if self._hooks_installed:
            return
        
        rm_process = self._get_rm_process()
        if not rm_process:
            self.logger.warning("RuntimeManager process not available for hooks")
            return
        
        # Hook _update_device_state
        if hasattr(rm_process, '_update_device_state'):
            self._original_update_state = rm_process._update_device_state
            rm_process._update_device_state = self._hooked_update_device_state
        
        # Hook _redistribute_sqs_after_failure
        if hasattr(rm_process, '_redistribute_sqs_after_failure'):
            self._original_redistribute = rm_process._redistribute_sqs_after_failure
            rm_process._redistribute_sqs_after_failure = self._hooked_redistribute
        
        self._hooks_installed = True
        self.logger.info("Adaptation hooks installed")
    
    def remove_hooks(self):
        """Remove hooks from RuntimeManager."""
        if not self._hooks_installed:
            return
        
        rm_process = self._get_rm_process()
        if rm_process:
            if self._original_update_state:
                rm_process._update_device_state = self._original_update_state
            if self._original_redistribute:
                rm_process._redistribute_sqs_after_failure = self._original_redistribute
        
        self._hooks_installed = False
        self.logger.info("Adaptation hooks removed")
    
    def _get_rm_process(self):
        """Get the RuntimeManagerProcess from RuntimeManager."""
        if hasattr(self.runtime_manager, 'manager_ensemble'):
            ensemble = self.runtime_manager.manager_ensemble
            if hasattr(ensemble, 'runtime_mgr_proc'):
                return ensemble.runtime_mgr_proc
        return self.runtime_manager  # May already be the process
    
    def _hooked_update_device_state(self, device_id, new_state):
        """Hooked version of _update_device_state to capture state transitions."""
        timestamp = time.time() - self.start_time
        
        self.metrics.event_timeline.append({
            'timestamp_sec': timestamp,
            'type': 'state_change',
            'device': device_id,
            'new_state': new_state
        })
        
        # Check for false positive (state changed but device was in glitch mode)
        if device_id in self.suppressed_heartbeats:
            if time.time() < self.suppressed_heartbeats[device_id]:
                # Still in glitch period but system detected failure
                if new_state == 'FAILED':
                    self.metrics.false_positives += 1
                    self.logger.warning(f"FALSE POSITIVE: {device_id} marked FAILED during glitch")
        
        # Call original
        if self._original_update_state:
            return self._original_update_state(device_id, new_state)
    
    def _hooked_redistribute(self, failed_device, new_mapping):
        """Hooked version of _redistribute_sqs_after_failure to capture adaptations."""
        start_time = time.time()
        
        # Call original
        result = None
        if self._original_redistribute:
            result = self._original_redistribute(failed_device, new_mapping)
        
        # Record adaptation
        adaptation_time = (time.time() - start_time) * 1000
        timestamp = time.time() - self.start_time
        
        self.metrics.adaptation_events += 1
        self.metrics.event_timeline.append({
            'timestamp_sec': timestamp,
            'type': 'adaptation',
            'failed_device': failed_device,
            'adaptation_time_ms': adaptation_time,
            'remapped_tasks': len(new_mapping) if new_mapping else 0
        })
        
        # Update recovery latency (time from failure injection to adaptation complete)
        if failed_device in self.injected_failures:
            self.metrics.recovery_latency_ms = adaptation_time
        
        return result
    
    def start(self):
        """Start event injection based on loaded schedule."""
        self.start_time = time.time()
        self.install_hooks()
        
        # Schedule each event
        for event in self.events:
            thread = threading.Thread(
                target=self._execute_event_delayed,
                args=(event,),
                daemon=True
            )
            thread.start()
            self.event_threads.append(thread)
        
        self.logger.info(f"Started event injection with {len(self.events)} scheduled events")
    
    def _execute_event_delayed(self, event: AdaptationEvent):
        """Execute event after specified delay."""
        time.sleep(event.time)
        self._execute_event(event)
    
    def _execute_event(self, event: AdaptationEvent):
        """Execute a single event."""
        timestamp = time.time() - self.start_time
        
        self.logger.info(f"[{timestamp:.2f}s] Executing event: {event.event_type} on {event.device}")
        
        self.metrics.event_timeline.append({
            'timestamp_sec': timestamp,
            'type': f'inject_{event.event_type}',
            'device': event.device
        })
        
        if event.event_type == 'failure':
            self._inject_failure(event.device)
        elif event.event_type == 'recovery':
            self._inject_recovery(event.device)
        elif event.event_type == 'glitch':
            self._inject_glitch(event.device, event.duration)
        elif event.event_type == 'new_device':
            self._inject_new_device(event.device, event.device_type)
        else:
            self.logger.error(f"Unknown event type: {event.event_type}")
    
    def _inject_failure(self, device_id: str):
        """Simulate device failure by marking it offline."""
        rm_process = self._get_rm_process()
        if not rm_process:
            self.logger.error("Cannot inject failure - RuntimeManager not available")
            return
        
        self.injected_failures.append(device_id)
        
        # Update device state
        if hasattr(rm_process, 'device_states'):
            rm_process.device_states[device_id] = 'FAILED'
        
        # Remove from connected ensembles (simulates network disconnection)
        if hasattr(rm_process, 'connected_ensembles'):
            if device_id in rm_process.connected_ensembles:
                # Store for potential recovery
                self._failed_ensemble_backup = {
                    device_id: rm_process.connected_ensembles[device_id]
                }
                del rm_process.connected_ensembles[device_id]
        
        # Trigger failure handling
        if hasattr(rm_process, '_handle_device_failure_confirmed'):
            rm_process._handle_device_failure_confirmed(device_id)
        
        self.logger.info(f"INJECTED FAILURE: {device_id}")
    
    def _inject_recovery(self, device_id: str):
        """Simulate device recovery by bringing it back online."""
        rm_process = self._get_rm_process()
        if not rm_process:
            self.logger.error("Cannot inject recovery - RuntimeManager not available")
            return
        
        self.recovered_devices.append(device_id)
        
        # Restore device state
        if hasattr(rm_process, 'device_states'):
            rm_process.device_states[device_id] = 'ACTIVE'
        
        # Restore to connected ensembles
        if hasattr(self, '_failed_ensemble_backup') and device_id in self._failed_ensemble_backup:
            if hasattr(rm_process, 'connected_ensembles'):
                rm_process.connected_ensembles[device_id] = self._failed_ensemble_backup[device_id]
        
        # Update heartbeat
        if hasattr(rm_process, 'device_heartbeats'):
            rm_process.device_heartbeats[device_id] = time.time()
        
        # Trigger rejoin handling
        if hasattr(rm_process, '_assess_migration_opportunities'):
            rm_process._assess_migration_opportunities(device_id)
        
        self.logger.info(f"INJECTED RECOVERY: {device_id}")
    
    def _inject_glitch(self, device_id: str, duration: float):
        """Simulate network glitch by suppressing heartbeats temporarily."""
        rm_process = self._get_rm_process()
        if not rm_process:
            self.logger.error("Cannot inject glitch - RuntimeManager not available")
            return
        
        end_time = time.time() + duration
        self.suppressed_heartbeats[device_id] = end_time
        
        # Set old heartbeat to trigger suspected state
        if hasattr(rm_process, 'device_heartbeats'):
            # Set heartbeat to past (will trigger timeout)
            rm_process.device_heartbeats[device_id] = time.time() - 30.0
        
        self.logger.info(f"INJECTED GLITCH: {device_id} for {duration}s")
        
        # Schedule heartbeat restoration
        def restore_heartbeat():
            time.sleep(duration)
            if hasattr(rm_process, 'device_heartbeats'):
                rm_process.device_heartbeats[device_id] = time.time()
            if device_id in self.suppressed_heartbeats:
                del self.suppressed_heartbeats[device_id]
            self.logger.info(f"GLITCH ENDED: {device_id} heartbeat restored")
        
        threading.Thread(target=restore_heartbeat, daemon=True).start()
    
    def _inject_new_device(self, device_id: str, device_type: str):
        """Simulate new device joining the system."""
        rm_process = self._get_rm_process()
        if not rm_process:
            self.logger.error("Cannot inject new device - RuntimeManager not available")
            return
        
        self.new_devices.append(device_id)
        
        # Create TTEnsembleInfo for new device
        from ticktalkpython.Query import TTEnsembleInfo
        ensemble_info = TTEnsembleInfo(
            name=device_id,
            address=f"127.0.0.1:9000",  # Simulated address
            components={'type': device_type}
        )
        
        # Add to connected ensembles
        if hasattr(rm_process, 'connected_ensembles'):
            rm_process.connected_ensembles[device_id] = ensemble_info
        
        # Initialize device state
        if hasattr(rm_process, 'device_states'):
            rm_process.device_states[device_id] = 'ACTIVE'
        
        if hasattr(rm_process, 'device_heartbeats'):
            rm_process.device_heartbeats[device_id] = time.time()
        
        # Trigger join handling
        if hasattr(rm_process, '_handle_enhanced_device_joining'):
            rm_process._handle_enhanced_device_joining(ensemble_info)
        
        self.logger.info(f"INJECTED NEW DEVICE: {device_id} ({device_type})")
    
    def wait_for_completion(self, timeout: float = 60.0):
        """Wait for all scheduled events to complete."""
        end_time = time.time() + timeout
        
        for thread in self.event_threads:
            remaining = end_time - time.time()
            if remaining > 0:
                thread.join(timeout=remaining)
        
        # Allow time for adaptations to complete
        time.sleep(2.0)
    
    def get_metrics(self) -> AdaptationMetrics:
        """Get collected adaptation metrics."""
        return self.metrics
    
    def cleanup(self):
        """Clean up hooks and state."""
        self.remove_hooks()
        self.suppressed_heartbeats.clear()
        self.injected_failures.clear()
        self.recovered_devices.clear()
        self.new_devices.clear()