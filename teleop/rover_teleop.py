#!/usr/bin/env python3
"""Foxglove panellerinden gelen girdiyi Gazebo eklem hızlarına çeviren ROS 2 düğümü.

Dinler : /foxglove_keys (String/JSON), /foxglove_input (Int8MultiArray), /EMERGENCY (Int8)
Yayınlar: /model/<model>/joint/<eklem>/cmd_vel (Float64)  -> cmd-bridge.yaml ile Gazebo'ya gider

NODE_CONTRACT.md kurallarına uyar: klavye için watchdog, boş 'held' = dur, acil durumda sıfırla.
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64, Int8, Int8MultiArray, String

import rover_logic as rl


class RoverTeleop(Node):
    def __init__(self):
        super().__init__("rover_teleop")
        self.declare_parameter("max_wheel_speed", 2.0)   # rad/s, tekerlek
        self.declare_parameter("max_arm_speed", 0.6)     # rad/s, kol eklemi
        self.declare_parameter("arc_ratio", 0.4)         # yay dönüşünde iç taraf hız oranı
        self.declare_parameter("publish_rate", 20.0)     # Hz
        self.declare_parameter("key_timeout", 0.3)       # s, watchdog
        self.declare_parameter("wheel_model", "atom_body")
        self.declare_parameter("arm_model", "atom_arm")

        wheel_model = self.get_parameter("wheel_model").value
        arm_model = self.get_parameter("arm_model").value

        self.pubs = {}
        for j in rl.LEFT_WHEELS + rl.RIGHT_WHEELS:
            self.pubs[j] = self.create_publisher(Float64, f"/model/{wheel_model}/joint/{j}/cmd_vel", 10)
        for j in rl.ARM_JOINTS:
            self.pubs[j] = self.create_publisher(Float64, f"/model/{arm_model}/joint/{j}/cmd_vel", 10)

        self.held = set()
        self.drive_power = 0.0
        self.arm_power = 0.0
        self.last_key_time = None
        self.input = [0] * 12
        self.estop_topic = False
        self.estop_input = False
        self.watchdog_tripped = False

        self.create_subscription(String, "/foxglove_keys", self.on_keys, 10)
        self.create_subscription(Int8MultiArray, "/foxglove_input", self.on_input, 10)
        self.create_subscription(Int8, "/EMERGENCY", self.on_emergency, 10)
        self.create_timer(1.0 / self.get_parameter("publish_rate").value, self.tick)
        self.get_logger().info("rover_teleop hazır: /foxglove_keys, /foxglove_input, /EMERGENCY dinleniyor")

    def on_keys(self, msg):
        self.held, self.drive_power, self.arm_power = rl.parse_keys(msg.data)
        self.last_key_time = self.get_clock().now()
        self.watchdog_tripped = False

    def on_input(self, msg):
        self.input = list(msg.data)
        self.estop_input = len(self.input) > rl.EMERGENCY_CHANNEL and self.input[rl.EMERGENCY_CHANNEL] != 0

    def on_emergency(self, msg):
        self.estop_topic = msg.data == 1
        self.get_logger().warn("ACİL DURUM aktif" if self.estop_topic else "Acil durum kalktı")

    def tick(self):
        held = self.held
        if held and self.last_key_time is not None:
            age = (self.get_clock().now() - self.last_key_time).nanoseconds / 1e9
            if age > self.get_parameter("key_timeout").value:
                held = set()  # watchdog: tuş bırakılma mesajı kaybolmuş olabilir, dur
                if not self.watchdog_tripped:
                    self.get_logger().warn("Klavye mesajı gelmiyor (watchdog), tuşlar sıfırlandı")
                    self.watchdog_tripped = True

        cmds = rl.combine(
            held, self.drive_power, self.arm_power, self.input,
            self.estop_topic or self.estop_input,
            max_wheel_speed=self.get_parameter("max_wheel_speed").value,
            max_arm_speed=self.get_parameter("max_arm_speed").value,
            arc_ratio=self.get_parameter("arc_ratio").value,
        )
        self.publish(cmds)

    def publish(self, cmds):
        for joint, value in cmds.items():
            self.pubs[joint].publish(Float64(data=float(value)))

    def stop(self):
        self.publish({j: 0.0 for j in self.pubs})


def main():
    rclpy.init()
    node = RoverTeleop()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            node.stop()
        except Exception:
            pass
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
