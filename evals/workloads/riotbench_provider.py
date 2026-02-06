# Copyright 2025 TTPython Extensions - RIoTBench Data Provider
#
# This module provides:
# 1. Task execution time provider (loads base times from riotbench_task_profiles.yaml)
# 2. Synthetic SenML data generators for RIoTBench workloads
#
# INTEGRATION WITH TTPYTHON:
# - Base execution times: riotbench_task_profiles.yaml (this package)
# - Device cpu_speed: device_types.yaml (TTPython core)
# - Scaling calculation: DeviceProfile.calculate_execution_time() (TTPython core)
#
# Workload Types (from RIoTBench paper):
# - TAXI: NYC Taxi trip data
# - CITY: City infrastructure sensors
# - FIT: Fitness/health wearable data  
# - SYS: System monitoring data
# - GRID: Smart grid power data

import os
import time
import random
import math
import yaml
from typing import Dict, Any, Optional

from ticktalkpython.DeviceProfile import get_profile_manager


# ============================================================================
# Task Profile Loader
# ============================================================================

def _load_task_profiles(yaml_path: Optional[str] = None) -> Dict[str, float]:
    """
    Load base execution times from riotbench_task_profiles.yaml.
    
    The base times are derived from RIoTBench paper measurements (Section 7.3)
    on Intel Xeon E5-2660, then scaled to Raspberry Pi 4 baseline (cpu_speed=1.0).
    
    DeviceProfile.calculate_execution_time() will then scale from this baseline
    to the actual target device using: actual_time = base_time / cpu_speed
    
    Args:
        yaml_path: Path to YAML file. If None, uses riotbench_task_profiles.yaml
        
    Returns:
        Dict mapping task_name -> base_time_sec
    """
    if yaml_path is None:
        # Look for YAML in same directory as this module
        module_dir = os.path.dirname(os.path.abspath(__file__))
        yaml_path = os.path.join(module_dir, 'riotbench_task_profiles.yaml')
    
    with open(yaml_path, 'r') as f:
        config = yaml.safe_load(f)
    
    # Extract base times from task_profiles
    base_times = {}
    default_time = config.get('default_base_time_sec', 0.005)
    
    for task_name, task_config in config.get('task_profiles', {}).items():
        base_times[task_name] = task_config.get('base_time_sec', default_time)
    
    base_times['_default'] = default_time
    
    return base_times


# Load task profiles at module import
_TASK_PROFILES = None


def _get_task_profiles() -> Dict[str, float]:
    """Get or load task profiles (lazy loading)."""
    global _TASK_PROFILES
    if _TASK_PROFILES is None:
        _TASK_PROFILES = _load_task_profiles()
    return _TASK_PROFILES


# ============================================================================
# Task Provider Class
# ============================================================================

class TaskProvider:
    """
    Provides execution time estimates for a RIoTBench task.
    
    Uses:
    - riotbench_task_profiles.yaml for base execution times
    - DeviceProfile (from TTPython) for device-specific scaling via cpu_speed
    """
    
    def __init__(self, task_name: str):
        """
        Create a task provider.
        
        Args:
            task_name: Name of the RIoTBench task (e.g., 'senml_parse', 'bloom_filter')
        """
        self.task_name = task_name
        
        # Get base time from YAML profiles
        profiles = _get_task_profiles()
        self.base_time_sec = profiles.get(task_name, profiles.get('_default', 0.005))
        
        # Get DeviceProfile manager from TTPython
        self._profile_manager = get_profile_manager()
    
    def get_execution_time(self, device_id: str) -> float:
        """
        Get execution time in MILLISECONDS for this task on the specified device.
        
        Uses DeviceProfile.calculate_execution_time() which applies:
            actual_time = base_time / cpu_speed
        
        Args:
            device_id: Device identifier (must match deployment.yaml device id)
            
        Returns:
            Execution time in milliseconds
        """
        # Get device profile (includes cpu_speed from device_types.yaml)
        profile = self._profile_manager.get_profile(device_id)
        
        # Calculate execution time using DeviceProfile's method
        exec_time_sec = profile.calculate_execution_time(self.base_time_sec)
        
        # Convert to milliseconds
        return exec_time_sec * 1000
    
    def get_base_time_ms(self) -> float:
        """Get base execution time in milliseconds (no device scaling)."""
        return self.base_time_sec * 1000


def get_task_provider(task_name: str) -> TaskProvider:
    """
    Factory function to get a task provider for the specified task.
    
    Args:
        task_name: Name of the RIoTBench task
        
    Returns:
        TaskProvider instance
    """
    return TaskProvider(task_name)


# ============================================================================
# SenML Data Generators
# ============================================================================

class SenMLGenerator:
    """Base class for generating synthetic SenML-format IoT sensor data."""
    
    def __init__(self, workload_type: str):
        self.workload_type = workload_type
        self.message_count = 0
        self.start_time = time.time()
        self.sensor_ids = self._generate_sensor_ids()
    
    def _generate_sensor_ids(self) -> list:
        """Generate a list of sensor IDs for this workload."""
        return [f'sensor_{i:04d}' for i in range(100)]
    
    def generate_message(self) -> Dict[str, Any]:
        """Generate a single SenML message. Override in subclasses."""
        self.message_count += 1
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'unit',
            'e': [{'n': 'value', 'v': random.uniform(0, 100), 'u': 'unit'}],
            'obs_type': 'generic',
        }


class TAXISenMLGenerator(SenMLGenerator):
    """
    Generate synthetic NYC Taxi trip data in SenML format.
    Features: pickup/dropoff locations, trip distance, fare, passenger count
    """
    
    def __init__(self):
        super().__init__('TAXI')
        self.sensor_ids = [f'taxi_{i:04d}' for i in range(500)]
        self.lat_range = (40.5, 40.9)   # NYC bounding box
        self.lon_range = (-74.1, -73.7)
    
    def generate_message(self) -> Dict[str, Any]:
        self.message_count += 1
        
        pickup_lat = random.uniform(*self.lat_range)
        pickup_lon = random.uniform(*self.lon_range)
        dropoff_lat = random.uniform(*self.lat_range)
        dropoff_lon = random.uniform(*self.lon_range)
        
        distance = math.sqrt((dropoff_lat - pickup_lat)**2 + 
                            (dropoff_lon - pickup_lon)**2) * 111  # km
        fare = 2.50 + (distance * 2.5) + random.uniform(0, 5)
        
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'mixed',
            'e': [
                {'n': 'pickup_lat', 'v': pickup_lat, 'u': 'deg'},
                {'n': 'pickup_lon', 'v': pickup_lon, 'u': 'deg'},
                {'n': 'dropoff_lat', 'v': dropoff_lat, 'u': 'deg'},
                {'n': 'dropoff_lon', 'v': dropoff_lon, 'u': 'deg'},
                {'n': 'distance_km', 'v': distance, 'u': 'km'},
                {'n': 'fare', 'v': fare, 'u': 'USD'},
                {'n': 'passenger_count', 'v': random.randint(1, 6), 'u': 'count'},
            ],
            'obs_type': 'taxi_trip',
        }


class CITYSenMLGenerator(SenMLGenerator):
    """
    Generate synthetic city infrastructure sensor data.
    Features: traffic flow, air quality, temperature, humidity
    """
    
    def __init__(self):
        super().__init__('CITY')
        self.sensor_ids = [f'city_sensor_{i:04d}' for i in range(200)]
        self.sensor_types = ['traffic', 'air_quality', 'weather']
    
    def generate_message(self) -> Dict[str, Any]:
        self.message_count += 1
        sensor_type = random.choice(self.sensor_types)
        
        if sensor_type == 'traffic':
            readings = [
                {'n': 'vehicle_count', 'v': random.randint(0, 500), 'u': 'count'},
                {'n': 'avg_speed', 'v': random.uniform(10, 80), 'u': 'km/h'},
                {'n': 'occupancy', 'v': random.uniform(0, 1), 'u': 'ratio'},
            ]
        elif sensor_type == 'air_quality':
            readings = [
                {'n': 'pm25', 'v': random.uniform(5, 150), 'u': 'ug/m3'},
                {'n': 'pm10', 'v': random.uniform(10, 200), 'u': 'ug/m3'},
                {'n': 'co2', 'v': random.uniform(350, 600), 'u': 'ppm'},
                {'n': 'aqi', 'v': random.randint(0, 300), 'u': 'index'},
            ]
        else:  # weather
            readings = [
                {'n': 'temperature', 'v': random.uniform(-10, 40), 'u': 'Cel'},
                {'n': 'humidity', 'v': random.uniform(20, 95), 'u': '%RH'},
                {'n': 'pressure', 'v': random.uniform(980, 1040), 'u': 'hPa'},
            ]
        
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'mixed',
            'e': readings,
            'obs_type': sensor_type,
        }


class FITSenMLGenerator(SenMLGenerator):
    """
    Generate synthetic fitness/health wearable data.
    Features: heart rate, steps, calories, sleep data
    """
    
    def __init__(self):
        super().__init__('FIT')
        self.sensor_ids = [f'wearable_{i:04d}' for i in range(100)]
        self.activity_states = ['resting', 'walking', 'running', 'sleeping']
    
    def generate_message(self) -> Dict[str, Any]:
        self.message_count += 1
        activity = random.choice(self.activity_states)
        
        if activity == 'resting':
            hr = random.gauss(70, 8)
            steps = 0
        elif activity == 'walking':
            hr = random.gauss(100, 10)
            steps = random.randint(50, 150)
        elif activity == 'running':
            hr = random.gauss(150, 15)
            steps = random.randint(150, 300)
        else:  # sleeping
            hr = random.gauss(55, 5)
            steps = 0
        
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'mixed',
            'e': [
                {'n': 'heart_rate', 'v': max(40, min(200, hr)), 'u': 'bpm'},
                {'n': 'steps', 'v': steps, 'u': 'count'},
                {'n': 'calories', 'v': random.uniform(0.5, 15), 'u': 'kcal'},
                {'n': 'activity', 'v': activity, 'u': 'state'},
            ],
            'obs_type': 'fitness',
        }


class SYSSenMLGenerator(SenMLGenerator):
    """
    Generate synthetic system monitoring data.
    Features: CPU usage, memory, disk I/O, network
    """
    
    def __init__(self):
        super().__init__('SYS')
        self.sensor_ids = [f'server_{i:04d}' for i in range(50)]
    
    def generate_message(self) -> Dict[str, Any]:
        self.message_count += 1
        
        # Simulate correlated system metrics
        load = random.uniform(0.1, 0.9)
        cpu_usage = load * 100 + random.gauss(0, 5)
        memory_usage = load * 80 + random.gauss(10, 5)
        
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'mixed',
            'e': [
                {'n': 'cpu_percent', 'v': max(0, min(100, cpu_usage)), 'u': '%'},
                {'n': 'memory_percent', 'v': max(0, min(100, memory_usage)), 'u': '%'},
                {'n': 'disk_read_bytes', 'v': random.randint(0, 10000000), 'u': 'B/s'},
                {'n': 'disk_write_bytes', 'v': random.randint(0, 5000000), 'u': 'B/s'},
                {'n': 'network_in_bytes', 'v': random.randint(0, 1000000), 'u': 'B/s'},
                {'n': 'network_out_bytes', 'v': random.randint(0, 500000), 'u': 'B/s'},
            ],
            'obs_type': 'system',
        }


class GRIDSenMLGenerator(SenMLGenerator):
    """
    Generate synthetic smart grid power consumption data.
    Features: voltage, current, power, energy consumption
    """
    
    def __init__(self):
        super().__init__('GRID')
        self.sensor_ids = [f'meter_{i:04d}' for i in range(200)]
    
    def generate_message(self) -> Dict[str, Any]:
        self.message_count += 1
        
        # Simulate realistic power readings
        voltage = random.gauss(120, 2)  # US standard
        current = random.uniform(0.5, 30)
        power_factor = random.uniform(0.85, 0.99)
        power = voltage * current * power_factor
        
        return {
            'bn': random.choice(self.sensor_ids),
            'bt': time.time(),
            'bu': 'mixed',
            'e': [
                {'n': 'voltage', 'v': voltage, 'u': 'V'},
                {'n': 'current', 'v': current, 'u': 'A'},
                {'n': 'power', 'v': power, 'u': 'W'},
                {'n': 'power_factor', 'v': power_factor, 'u': 'ratio'},
                {'n': 'frequency', 'v': random.gauss(60, 0.1), 'u': 'Hz'},
                {'n': 'energy_kwh', 'v': random.uniform(0, 0.1), 'u': 'kWh'},
            ],
            'obs_type': 'power',
        }


# Generator factory
_GENERATORS = {
    'TAXI': TAXISenMLGenerator,
    'CITY': CITYSenMLGenerator,
    'FIT': FITSenMLGenerator,
    'SYS': SYSSenMLGenerator,
    'GRID': GRIDSenMLGenerator,
}


def get_senml_generator(workload_type: str) -> SenMLGenerator:
    """
    Factory function to get a SenML generator for the specified workload.
    
    Args:
        workload_type: One of 'TAXI', 'CITY', 'FIT', 'SYS', 'GRID'
        
    Returns:
        SenMLGenerator instance for the workload type
    """
    generator_class = _GENERATORS.get(workload_type.upper())
    if generator_class:
        return generator_class()
    else:
        return SenMLGenerator(workload_type)