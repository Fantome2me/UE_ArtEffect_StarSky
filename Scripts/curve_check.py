import math
# 复算新曲线，确认单调、无拐点、1/3 处进度
for K in (9.0,):
    print("k = %.1f" % K)
    prev = 0.0
    for i in range(0, 11):
        t = i / 10.0
        u = math.log(1 + K*t) / math.log(1 + K)
        rate = (u - prev) / 0.1 if i else float('nan')
        print("  t=%.1f  energy=%.4f  angle=%6.1f deg  平均速率=%.3f%s"
              % (t, u, u*180.0, rate, "  <-- 1/3" if i == 3 else ""))
        prev = u
    t = 1/3.0
    print("  1/3 处能量 = %.3f (%.1f deg)" % (math.log(1+K*t)/math.log(1+K), math.log(1+K*t)/math.log(1+K)*180))