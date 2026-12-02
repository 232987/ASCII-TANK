# 【C3 调试工具：在电脑的 Thonny 里运行，不用存进板子】
import time
import struct
from machine import Pin, I2C

SDA = 4
SCL = 5
N = 50

i2c = I2C(0, sda=Pin(SDA), scl=Pin(SCL), freq=400000)

found = i2c.scan()
addr = None
for a in (0x1D, 0x1E):
    if a in found:
        addr = a
        break
if addr is None:
    print("没找到 0x1D 或 0x1E，先检查接线，再跑 imu_test.py")
    raise SystemExit
if i2c.readfrom_mem(addr, 0x0F, 1)[0] != 0x3F:
    print("芯片 ID 不是 0x3F，先跑 imu_test.py 确认")
    raise SystemExit

i2c.writeto_mem(addr, 0x20, bytes([0x6F]))
i2c.writeto_mem(addr, 0x24, bytes([0x00]))
i2c.writeto_mem(addr, 0x25, bytes([0x10]))
time.sleep_ms(50)

AX = "XYZ"


def sample():
    s = [0, 0, 0]
    lo = [32767, 32767, 32767]
    hi = [-32768, -32768, -32768]
    for _ in range(N):
        r = struct.unpack("<hhh", i2c.readfrom_mem(addr, 0x28, 6))
        for i in range(3):
            s[i] += r[i]
            if r[i] < lo[i]:
                lo[i] = r[i]
            if r[i] > hi[i]:
                hi[i] = r[i]
        time.sleep_ms(20)
    avg = [s[i] / N for i in range(3)]
    spread = max(hi[i] - lo[i] for i in range(3))
    return avg, spread


def face(avg):
    k = 0
    for i in (1, 2):
        if abs(avg[i]) > abs(avg[k]):
            k = i
    oth = max(abs(avg[i]) for i in range(3) if i != k)
    sg = 1 if avg[k] > 0 else -1
    return k, sg, oth


print("把模块的 6 个面依次朝上平放在桌上，每个面一次，顺序随意")
print("放稳后，点一下下面的 Shell 窗口，按回车开始采样（约 1 秒，期间别碰）")
print()

faces = {}
while len(faces) < 6:
    input("已完成 %d/6，放好下一个面后按回车：" % len(faces))
    avg, spread = sample()
    k, sg, oth = face(avg)
    name = ("+" if sg > 0 else "-") + AX[k]
    big = abs(avg[k])
    if spread > big * 0.05:
        print("  没放稳，数值在抖，重来一次")
        continue
    if big < 3 * oth:
        print("  没放平，三个轴都有读数，请把模块平放在桌面上再试")
        continue
    if (k, sg) in faces:
        print("  %s 朝上这个面已经测过了，请换一个面" % name)
        continue
    faces[(k, sg)] = avg
    print("  记下：%s 朝上" % name)

off = [0.0, 0.0, 0.0]
sc = [0.0, 0.0, 0.0]
for i in range(3):
    p = faces[(i, 1)][i]
    n = faces[(i, -1)][i]
    off[i] = (p + n) / 2
    sc[i] = (p - n) / 2

mean_sc = (sc[0] + sc[1] + sc[2]) / 3

print()
print("校准结果（单位是原始计数）")
for i in range(3):
    dev = (sc[i] / mean_sc - 1) * 100
    print("  %s 轴：零偏 %+.0f，每 1g = %.0f 计数（和三轴平均差 %+.1f%%）" % (
        AX[i], off[i], sc[i], dev))

print()
print("用校准值换算后，6 个面的结果：")
worst = 0.0
for (k, sg), avg in faces.items():
    g = [(avg[i] - off[i]) / sc[i] for i in range(3)]
    mag = (g[0] * g[0] + g[1] * g[1] + g[2] * g[2]) ** 0.5
    cross = max(abs(g[i]) for i in range(3) if i != k)
    if abs(mag - 1.0) > worst:
        worst = abs(mag - 1.0)
    print("  %s 朝上：合力 %.2f，另两轴最大 %.2f" % (
        ("+" if sg > 0 else "-") + AX[k], mag, cross))

print()
if worst < 0.03:
    print("校准后 6 个面合力都接近 1.00，没问题")
else:
    print("校准后最大偏差 %.2f，把整段输出发给我" % worst)

try:
    with open("cal.py", "w") as f:
        f.write("OFFSET = (%.1f, %.1f, %.1f)\n" % (off[0], off[1], off[2]))
        f.write("SCALE = (%.1f, %.1f, %.1f)\n" % (sc[0], sc[1], sc[2]))
    print("已保存到板子上的 cal.py")
except Exception as ex:
    print("cal.py 没存成：", ex)

print()
print("OFFSET = (%.1f, %.1f, %.1f)" % (off[0], off[1], off[2]))
print("SCALE = (%.1f, %.1f, %.1f)" % (sc[0], sc[1], sc[2]))
