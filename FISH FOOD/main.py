import os
import time
import struct
import network
import espnow
from machine import Pin, I2C

import card_config as C

BCAST = b"\xff\xff\xff\xff\xff\xff"

try:
    import cal
    OFFSET = cal.OFFSET
    SCALE = cal.SCALE
except ImportError:
    OFFSET = (0.0, 0.0, 0.0)
    SCALE = (16384.0, 16384.0, 16384.0)
    print("没找到 cal.py，先用默认校准值，建议先跑 imu_cal.py")

led = Pin(C.PIN_LED, Pin.OUT)
led.value(1 - C.LED_ON)
btn = Pin(C.PIN_BTN, Pin.IN, Pin.PULL_UP)

sta = network.WLAN(network.STA_IF)
sta.active(True)
e = espnow.ESPNow()
e.active(True)
e.add_peer(BCAST)

seq = os.urandom(1)[0]
led_off_at = 0
led_lit = False

i2c = I2C(0, sda=Pin(C.PIN_SDA), scl=Pin(C.PIN_SCL), freq=400000)


def imu_init():
    found = i2c.scan()
    for a in (0x1D, 0x1E):
        if a in found and i2c.readfrom_mem(a, 0x0F, 1)[0] == 0x3F:
            i2c.writeto_mem(a, 0x20, bytes([0x6F]))
            i2c.writeto_mem(a, 0x24, bytes([0x00]))
            i2c.writeto_mem(a, 0x25, bytes([0x10]))
            time.sleep_ms(50)
            return a
    return None


addr = imu_init()


def read_g():
    r = struct.unpack("<hhh", i2c.readfrom_mem(addr, 0x28, 6))
    return [(r[0] - OFFSET[0]) / SCALE[0],
            (r[1] - OFFSET[1]) / SCALE[1],
            (r[2] - OFFSET[2]) / SCALE[2]]


def length(v):
    return (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) ** 0.5


def blink(n):
    for _ in range(n):
        led.value(C.LED_ON)
        time.sleep_ms(120)
        led.value(1 - C.LED_ON)
        time.sleep_ms(120)


def send_feed():
    global seq, led_off_at, led_lit
    seq = (seq + 1) & 0xFF
    msg = C.FEED_KEY + bytes([seq])
    for _ in range(C.SEND_REPEAT):
        try:
            e.send(BCAST, msg)
        except OSError as ex:
            print("发送出错:", ex)
        time.sleep_ms(C.SEND_GAP_MS)
    led.value(C.LED_ON)
    led_lit = True
    led_off_at = time.ticks_add(time.ticks_ms(), 200)
    print("已发送撒鱼食，序号", seq)


def capture_ref():
    avg = [0.0, 0.0, 0.0]
    for _ in range(10):
        s = [0.0, 0.0, 0.0]
        lo = [9.0, 9.0, 9.0]
        hi = [-9.0, -9.0, -9.0]
        for _ in range(40):
            g = read_g()
            for i in range(3):
                s[i] += g[i]
                if g[i] < lo[i]:
                    lo[i] = g[i]
                if g[i] > hi[i]:
                    hi[i] = g[i]
            time.sleep_ms(10)
        avg = [s[0] / 40, s[1] / 40, s[2] / 40]
        if max(hi[i] - lo[i] for i in range(3)) < 0.15:
            break
        print("姿势没放稳，重新记")
    return avg


def load_pose():
    try:
        import pose
        v = pose.REF
        return [v[0], v[1], v[2]]
    except Exception:
        return None


def save_pose(v):
    try:
        with open("pose.py", "w") as f:
            f.write("REF = (%.4f, %.4f, %.4f)\n" % (v[0], v[1], v[2]))
    except OSError as ex:
        print("姿势没存成:", ex)


lp = [0.0, 0.0, 1.0]
ref_u = [0.0, 0.0, 1.0]


def set_pose():
    global lp, ref_u, flipped, hits, sess_hits, sess_feeds
    time.sleep_ms(500)
    avg = capture_ref()
    n = length(avg)
    ref_u = [avg[0] / n, avg[1] / n, avg[2] / n]
    save_pose(ref_u)
    lp = list(avg)
    flipped = False
    hits = 0
    sess_hits = 0
    sess_feeds = 0
    blink(2)
    print("姿势已保存")


if addr is None:
    print("没找到加速度计，只能用 BOOT 键发送，先跑 imu_test.py 检查")
else:
    saved = load_pose()
    if saved is not None:
        ref_u = saved
        lp = list(saved)
        print("已读取保存的姿势，开机不用再静止")
    else:
        led.value(C.LED_ON)
        print("还没有保存的姿势，请把卡片放在平时拿的姿势，别动，正在记")
        lp = capture_ref()
        n = length(lp)
        ref_u = [lp[0] / n, lp[1] / n, lp[2] / n]
        save_pose(ref_u)
        led.value(1 - C.LED_ON)
        print("姿势已记下并保存，合力 %.2f" % n)

flipped = False
was_above = False
hits = 0
sess_hits = 0
sess_feeds = 0
last_hit = 0
dot = 1.0
dyn = 0.0
last_dbg = 0
btn_prev = 1
press_at = 0
hold_marked = False
per_feed = C.SHAKES * C.HITS_PER_SHAKE

while True:
    now = time.ticks_ms()

    b = btn.value()
    if b == 0 and btn_prev == 1:
        press_at = now
        hold_marked = False
    elif b == 0:
        if (not hold_marked and addr is not None
                and time.ticks_diff(now, press_at) >= C.POSE_HOLD_MS):
            hold_marked = True
            led.value(C.LED_ON)
            print("松手就保存当前姿势")
    elif btn_prev == 0:
        held = time.ticks_diff(now, press_at)
        if hold_marked:
            led.value(1 - C.LED_ON)
            set_pose()
        elif held < C.SHORT_PRESS_MS and C.BTN_FEED:
            send_feed()
    btn_prev = b

    if addr is not None:
        g = read_g()
        for i in range(3):
            lp[i] += C.ALPHA * (g[i] - lp[i])
        n = length(lp)
        if n > 0.2:
            dot = (lp[0] * ref_u[0] + lp[1] * ref_u[1] + lp[2] * ref_u[2]) / n
        dyn = length([g[0] - lp[0], g[1] - lp[1], g[2] - lp[2]])

        if not flipped and dot < C.FLIP_ON:
            flipped = True
            print("倒过来了")
        elif flipped and dot > C.FLIP_OFF:
            flipped = False
            print("放回去了")

        above = dyn > C.SHAKE_G
        rise = above and not was_above
        was_above = above

        if rise and flipped and time.ticks_diff(now, last_hit) >= C.HIT_GAP_MS:
            last_hit = now
            sess_hits += 1
            hits += 1
            if hits >= per_feed:
                hits -= per_feed
                if C.MAX_FEEDS == 0 or sess_feeds < C.MAX_FEEDS:
                    sess_feeds += 1
                    send_feed()

        if sess_hits > 0 and time.ticks_diff(now, last_hit) >= C.QUIET_MS:
            print("这一轮：冲击 %d 次，约 %d 下，撒 %d 次，零头 %d 次冲击作废" % (
                sess_hits, sess_hits // C.HITS_PER_SHAKE, sess_feeds, hits))
            hits = 0
            sess_hits = 0
            sess_feeds = 0

        if C.DEBUG and time.ticks_diff(now, last_dbg) >= 200:
            last_dbg = now
            print("夹角余弦 %+.2f  倒过来 %d  偏离 %.2f  冲击 %d" % (
                dot, flipped, dyn, hits))

    if led_lit and time.ticks_diff(now, led_off_at) >= 0:
        led.value(1 - C.LED_ON)
        led_lit = False

    time.sleep_ms(C.LOOP_MS)
