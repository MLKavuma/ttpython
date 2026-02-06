# Copyright 2025 TTPython Extensions - Data Provider
#
# Data abstraction layer for TTPython evaluation workloads.
# Provides timing-accurate synthetic data based on RIoT benchmark profiles.
#
# Place this file in: evals/data_provider.py

"""
Data Provider for TTPython Evaluation
=====================================

Provides synthetic sensor data with realistic timing characteristics
based on RIoT benchmark profiles. Allows CAV workloads to run without
real sensor data while maintaining timing accuracy for QPF evaluation.

Profiles:
- riot_edge_ai: Edge AI inference (YOLO-like, ~30 FPS)
- riot_realtime: Real-time control (~60 FPS, tight deadlines)
- riot_batch: Batch processing (~10 FPS, higher throughput)
"""

import time
import random
from abc import ABC, abstractmethod
from typing import Tuple, List, Dict, Any, Optional


# =============================================================================
# RIOT TIMING PROFILES
# =============================================================================

RIOT_PROFILES = {
    'riot_edge_ai': {
        'description': 'Edge AI inference (image classification, object detection)',
        'camera_sample_ms': 33.3,           # 30 FPS capture
        'camera_process_ms': {
            'raspberry_pi_4': 450,
            'jetson_nano': 85,
            'nvidia_jetson_xavier': 35,
            'server_x86': 25
        },
        'lidar_sample_ms': 100,             # 10 Hz LiDAR
        'lidar_process_ms': {
            'raspberry_pi_4': 120,
            'jetson_nano': 45,
            'nvidia_jetson_xavier': 20,
            'server_x86': 15
        },
        'fusion_ms': {
            'raspberry_pi_4': 80,
            'jetson_nano': 30,
            'nvidia_jetson_xavier': 15,
            'server_x86': 10
        },
        'global_fusion_ms': {
            'raspberry_pi_4': 150,
            'jetson_nano': 60,
            'nvidia_jetson_xavier': 30,
            'server_x86': 20
        },
        'data_sizes': {
            'camera_frame_bytes': 1280 * 720 * 3,
            'lidar_frame_bytes': 150000,
            'fusion_result_bytes': 5000,
            'global_fusion_bytes': 15000
        }
    },
    
    'riot_realtime': {
        'description': 'Real-time control with tight deadlines',
        'camera_sample_ms': 16.7,           # 60 FPS
        'camera_process_ms': {
            'raspberry_pi_4': 200,
            'jetson_nano': 40,
            'nvidia_jetson_xavier': 15,
            'server_x86': 10
        },
        'lidar_sample_ms': 50,              # 20 Hz LiDAR
        'lidar_process_ms': {
            'raspberry_pi_4': 60,
            'jetson_nano': 25,
            'nvidia_jetson_xavier': 10,
            'server_x86': 8
        },
        'fusion_ms': {
            'raspberry_pi_4': 40,
            'jetson_nano': 15,
            'nvidia_jetson_xavier': 8,
            'server_x86': 5
        },
        'global_fusion_ms': {
            'raspberry_pi_4': 80,
            'jetson_nano': 30,
            'nvidia_jetson_xavier': 15,
            'server_x86': 10
        },
        'data_sizes': {
            'camera_frame_bytes': 640 * 480 * 3,
            'lidar_frame_bytes': 75000,
            'fusion_result_bytes': 2000,
            'global_fusion_bytes': 8000
        }
    },
    
    'riot_batch': {
        'description': 'Batch data processing, higher throughput',
        'camera_sample_ms': 100,            # 10 FPS
        'camera_process_ms': {
            'raspberry_pi_4': 800,
            'jetson_nano': 200,
            'nvidia_jetson_xavier': 80,
            'server_x86': 50
        },
        'lidar_sample_ms': 200,             # 5 Hz
        'lidar_process_ms': {
            'raspberry_pi_4': 250,
            'jetson_nano': 100,
            'nvidia_jetson_xavier': 40,
            'server_x86': 30
        },
        'fusion_ms': {
            'raspberry_pi_4': 150,
            'jetson_nano': 60,
            'nvidia_jetson_xavier': 25,
            'server_x86': 15
        },
        'global_fusion_ms': {
            'raspberry_pi_4': 300,
            'jetson_nano': 120,
            'nvidia_jetson_xavier': 50,
            'server_x86': 30
        },
        'data_sizes': {
            'camera_frame_bytes': 1920 * 1080 * 3,
            'lidar_frame_bytes': 300000,
            'fusion_result_bytes': 10000,
            'global_fusion_bytes': 30000
        }
    }
}


# =============================================================================
# ABSTRACT PROVIDERS
# =============================================================================

class CameraProvider(ABC):
    """Abstract camera data provider."""
    
    @abstractmethod
    def get_frame(self) -> Tuple[Any, float]:
        """Return (frame_data, timestamp)."""
        pass
    
    @abstractmethod
    def get_execution_time(self, device_type: str) -> float:
        """Return expected execution time in ms for given device."""
        pass


class LidarProvider(ABC):
    """Abstract LiDAR data provider."""
    
    @abstractmethod
    def get_frame(self) -> Tuple[List, List, float]:
        """Return (localization, lidar_frame, timestamp)."""
        pass
    
    @abstractmethod
    def get_execution_time(self, device_type: str) -> float:
        """Return expected execution time in ms for given device."""
        pass


# =============================================================================
# RIOT-BASED SYNTHETIC PROVIDERS
# =============================================================================

class RIoTCameraProvider(CameraProvider):
    """
    Camera provider using RIoT timing profiles.
    Generates synthetic frames with realistic sizes and timing.
    """
    
    def __init__(self, cav_num: int, profile_name: str = 'riot_edge_ai'):
        self.cav_num = cav_num
        self.profile = RIOT_PROFILES[profile_name]
        self.frame_count = 0
        self.start_time = time.time()
        
        # Calculate frame dimensions from data size
        frame_bytes = self.profile['data_sizes']['camera_frame_bytes']
        total_pixels = frame_bytes // 3
        self.width = int((total_pixels * 16 / 9) ** 0.5)
        self.height = int(self.width * 9 / 16)
    
    def get_frame(self) -> Tuple[Any, float]:
        """Get next camera frame with realistic timing."""
        # Simulate sampling delay
        sample_time_sec = self.profile['camera_sample_ms'] / 1000
        
        # Create synthetic frame (list of pixel values - no numpy needed)
        # Just create a small representative sample, not full frame
        frame = {
            'width': self.width,
            'height': self.height,
            'channels': 3,
            'sample_pixels': [[random.randint(0, 255) for _ in range(3)] for _ in range(100)]
        }
        
        # Calculate timestamp
        self.frame_count += 1
        timestamp = self.start_time + (self.frame_count * sample_time_sec)
        
        return frame, timestamp
    
    def get_execution_time(self, device_type: str) -> float:
        """Get expected processing time for device."""
        return self.profile['camera_process_ms'].get(device_type, 100)


class RIoTLidarProvider(LidarProvider):
    """
    LiDAR provider using RIoT timing profiles.
    Generates synthetic point clouds with realistic sizes and timing.
    """
    
    def __init__(self, cav_num: int, profile_name: str = 'riot_edge_ai'):
        self.cav_num = cav_num
        self.profile = RIOT_PROFILES[profile_name]
        self.frame_count = 0
        self.start_time = time.time()
        
        # Simulated vehicle position (offset by cav_num)
        self.position = [cav_num * -0.75, 0.0, 0.0]  # x, y, heading
        
        # Number of points based on data size
        frame_bytes = self.profile['data_sizes']['lidar_frame_bytes']
        self.num_points = frame_bytes // 12  # ~12 bytes per point
    
    def get_frame(self) -> Tuple[List, List, float]:
        """Get next LiDAR frame with realistic timing."""
        sample_time_sec = self.profile['lidar_sample_ms'] / 1000
        
        # Create synthetic point cloud
        lidar_frame = []
        for i in range(min(50, self.num_points // 10)):
            point = {
                'x': random.uniform(-10, 10),
                'y': random.uniform(-10, 10),
                'z': random.uniform(0, 2),
                'intensity': random.uniform(0, 1)
            }
            lidar_frame.append(point)
        
        # Update simulated position
        self.position[2] += 0.01
        
        # Calculate timestamp
        self.frame_count += 1
        timestamp = self.start_time + (self.frame_count * sample_time_sec)
        
        return self.position.copy(), lidar_frame, timestamp
    
    def get_execution_time(self, device_type: str) -> float:
        """Get expected processing time for device."""
        return self.profile['lidar_process_ms'].get(device_type, 50)


# =============================================================================
# FACTORY FUNCTIONS
# =============================================================================

def get_camera_provider(cav_num: int, 
                        profile: str = 'riot_edge_ai',
                        **kwargs) -> CameraProvider:
    """
    Get camera provider.
    
    Args:
        cav_num: CAV identifier (0, 1, 2, ...)
        profile: RIoT timing profile name
    
    Returns:
        CameraProvider instance
    """
    return RIoTCameraProvider(cav_num, profile)


def get_lidar_provider(cav_num: int,
                       profile: str = 'riot_edge_ai',
                       **kwargs) -> LidarProvider:
    """
    Get LiDAR provider.
    
    Args:
        cav_num: CAV identifier (0, 1, 2, ...)
        profile: RIoT timing profile name
    
    Returns:
        LidarProvider instance
    """
    return RIoTLidarProvider(cav_num, profile)


def get_timing_profile(profile: str = 'riot_edge_ai') -> Dict[str, Any]:
    """Get complete timing profile for evaluation configuration."""
    return RIOT_PROFILES.get(profile, RIOT_PROFILES['riot_edge_ai'])