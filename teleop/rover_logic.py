"""Saf eşleme mantığı (ROS bağımlılığı yok, bu yüzden tek başına test edilebilir).

Foxglove eklentisinin yayınladığı ham girdiyi Gazebo eklem hızlarına (rad/s) çevirir.
Kaynaklar:
  /foxglove_keys   -> klavye (WASD + kol tuşları), JSON
  /foxglove_input  -> ekrandaki butonlar/kaydırıcılar, 12 kanallı Int8MultiArray
"""
import json

# Gazebo modelindeki eklemler (assets/atom_body.sdf ve atom_arm.sdf)
LEFT_WHEELS = ("LL_FW", "LL_BW")
RIGHT_WHEELS = ("RL_FW", "RL_BW")
ARM_JOINTS = ("STEM_A1", "A1_A2", "A2_A3", "A3_A4", "A4_A5")

# /foxglove_input kanalı -> simülasyondaki kol eklemi (CONTROL_MAPPING.md'ye göre VARSAYIM,
# gerçek rover eşlemesi onaylanmadı; burayı kendi rover'ına göre değiştir)
#   7 = BR (taban)      -> STEM_A1  (taban dönüşü)
#  10 = B2 (omuz)       -> A1_A2
#   9 = B1 (üst kol)    -> A2_A3
#   5 = GR (dirsek)     -> A3_A4
#   4 = U1 (ön kol)     -> A4_A5
# Kanal 6 (gripper) simülasyonda sabit eklem olduğu için kullanılmıyor.
ARM_INPUT_CHANNEL = {"STEM_A1": 7, "A1_A2": 10, "A2_A3": 9, "A3_A4": 5, "A4_A5": 4}

# Klavye (KeyboardEvent.code): eklem -> (artı yön tuşu, eksi yön tuşu)
ARM_KEYS = {
    "STEM_A1": ("ArrowRight", "ArrowLeft"),
    "A1_A2": ("ArrowUp", "ArrowDown"),
    "A2_A3": ("KeyR", "KeyF"),
    "A3_A4": ("KeyT", "KeyG"),
    "A4_A5": ("KeyY", "KeyH"),
}

EMERGENCY_CHANNEL = 11


def clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def parse_keys(payload):
    """/foxglove_keys JSON -> (held:set, drive_power 0-1, arm_power 0-1). Bozuk veri -> boş."""
    try:
        d = json.loads(payload)
        held = {k for k in d.get("held", []) if isinstance(k, str)}
        power = d.get("power", {})
        return (
            held,
            clamp(float(power.get("drive", 0)) / 100.0, 0.0, 1.0),
            clamp(float(power.get("arm", 0)) / 100.0, 0.0, 1.0),
        )
    except (ValueError, TypeError, AttributeError):
        return set(), 0.0, 0.0


def drive_from_keys(held, power, arc_ratio=0.4):
    """W/S ileri-geri, A/D yerinde dönüş, W/S ile birlikte A/D yay çizerek dönüş.
    Dönen (sol, sağ) değerleri -power..+power aralığındadır."""
    f = (1 if "KeyW" in held else 0) - (1 if "KeyS" in held else 0)
    t = (1 if "KeyD" in held else 0) - (1 if "KeyA" in held else 0)  # +1 = sağa
    if f == 0:
        return t * power, -t * power  # yerinde dönüş: sol ileri, sağ geri = sağa
    if t == 0:
        return f * power, f * power
    inner = f * arc_ratio * power
    outer = f * power
    return (outer, inner) if t > 0 else (inner, outer)


def arm_from_keys(held, power):
    out = {}
    for joint, (pos, neg) in ARM_KEYS.items():
        out[joint] = ((1 if pos in held else 0) - (1 if neg in held else 0)) * power
    return out


def from_input(data):
    """/foxglove_input (12 kanal, -100..100) -> (sol, sağ, {eklem: değer}, acil_durum)."""
    data = list(data)
    if len(data) < 12:
        return 0.0, 0.0, {j: 0.0 for j in ARM_JOINTS}, False
    left = clamp(data[0] / 100.0)
    right = clamp(data[1] / 100.0)
    arm = {j: clamp(data[ch] / 100.0) for j, ch in ARM_INPUT_CHANNEL.items()}
    return left, right, arm, data[EMERGENCY_CHANNEL] != 0


def combine(held, drive_power, arm_power, input_data, emergency,
            max_wheel_speed=2.0, max_arm_speed=0.6, arc_ratio=0.4):
    """Tüm kaynakları birleştirip {eklem: rad/s} üretir. Acil durumda hepsi 0."""
    cmds = {j: 0.0 for j in LEFT_WHEELS + RIGHT_WHEELS + ARM_JOINTS}
    if emergency:
        return cmds

    kl, kr = drive_from_keys(held, drive_power, arc_ratio)
    il, ir, iarm, _ = from_input(input_data)
    left = clamp(kl + il)
    right = clamp(kr + ir)
    for j in LEFT_WHEELS:
        cmds[j] = left * max_wheel_speed
    for j in RIGHT_WHEELS:
        cmds[j] = right * max_wheel_speed

    karm = arm_from_keys(held, arm_power)
    for j in ARM_JOINTS:
        cmds[j] = clamp(karm[j] + iarm[j]) * max_arm_speed
    return cmds
