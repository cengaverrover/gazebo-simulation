from launch import LaunchDescription
from launch.actions import ExecuteProcess, DeclareLaunchArgument
from launch.conditions import IfCondition
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch.substitutions import Command, LaunchConfiguration
import os

# This launch file launches a simulation that publishes all its data to ROS and Foxglove
# Used for testing foxglove controls or reading flawless data
# Author: Dena Vafadar Afshar

def generate_launch_description():

    root = os.getcwd()

    world = LaunchConfiguration('world')
    teleop = LaunchConfiguration('teleop')

    urdf = os.path.join(root, "assets", "atom_full.urdf")
    bridge_config = os.path.join(root, "configs", "ros-gz-bridge.yaml")
    cmd_bridge_config = os.path.join(root, "configs", "cmd-bridge.yaml")

    # Sensor frames that Gazebo publishes but the URDF does not contain.
    # Without these Foxglove shows "Missing transform" for the cameras.
    # NOTE: identity transforms (sensors are drawn at the rover origin).
    extra_sensor_frames = [
        'atom/atom_body/depth_camera/depth_sensor',
        'atom/atom_body/depth_camera/camera_sensor',
        'atom/atom_arm/arm_camera/camera_sensor',
    ]

    return LaunchDescription([
        
        # Default world selection
        DeclareLaunchArgument(
            'world',
            default_value='flat_world.sdf'
        ),

        # Set teleop:=false to start without the Foxglove teleop node
        DeclareLaunchArgument(
            'teleop',
            default_value='true'
        ),

        # Launches simulation
        ExecuteProcess(
            cmd=['ign', 'gazebo', world],
            cwd=root,
            output='screen'
        ),

        # Robot state publisher (+joint state publisher lives in ros_gz_bridge), needed by foxglove
        Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            arguments=[urdf],
            parameters=[{'use_sim_time': True}],
            remappings=[
                ('/joint_states', '/rover/joint_states'),
                ('/robot_description', '/rover/robot_description')
            ],
            output='screen'
        ),
        # ros->foxglove bridge
        Node(
            package='foxglove_bridge',
            executable='foxglove_bridge',
            output='screen'
        ),

        # gz->ros bridge
        Node(
            package='ros_gz_bridge',
            executable='parameter_bridge',
            parameters=[{
                'config_file': bridge_config
            }],
            cwd=os.path.join(root, "configs"),
            output='screen'
        ),

        # ros->gz joint velocity commands (published by teleop/rover_teleop.py)
        Node(
            package='ros_gz_bridge',
            executable='parameter_bridge',
            name='cmd_bridge',
            parameters=[{
                'config_file': cmd_bridge_config
            }],
            output='screen',
            condition=IfCondition(teleop)
        ),

        # Foxglove panels (/foxglove_keys, /foxglove_input, /EMERGENCY) -> joint commands
        ExecuteProcess(
            cmd=['python3', 'rover_teleop.py'],
            cwd=os.path.join(root, "teleop"),
            output='screen',
            condition=IfCondition(teleop)
        ),

        # URDF file host, used by foxglove
        ExecuteProcess(
            cmd=[
                'npx', 'http-server',
                'assets',
                '-p', '8000',
                '--cors'
            ],
            cwd=root,
            output='screen'
        ),

        # Fixes the lidar topic name mismatch between the URDF and SDF files.
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            arguments=[
                '0','0','0','0','0','0',
                'atom/atom_body/Lidar_Link',
                'atom/atom_body/Lidar_Link/gpu_lidar'
            ],
        ),

        # TF publisher
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            arguments=[
                '0', '0', '0', #xyz
                '0', '0', '0', #rpy
                'atom',
                'atom/atom_body/Lidar_Link/gpu_lidar'
            ],
            output='screen'
        ),

        # Camera frames missing from the URDF (see extra_sensor_frames above)
        *[
            Node(
                package='tf2_ros',
                executable='static_transform_publisher',
                arguments=['--frame-id', 'atom', '--child-frame-id', frame],
            )
            for frame in extra_sensor_frames
        ],
    ])
