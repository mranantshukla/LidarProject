# 01 — File inspection & packet statistics

* File: `e1r_20261013_173500.pcap` — 1,091,572,962 bytes, SHA-256 `1f150300573b70159b8b8da6096bad4dd5fc5e6539a755fd0ddbc2178a8e5880`
* Container: **pcap** (classic libpcap, little-endian, µs timestamps, linktype 1 = Ethernet). Not Zstandard-compressed despite the brief; no decompression needed.
* Records: 878,961; duration 299.997 s; truncated records: 0; non-UDP: 0

| src | dst | sport | dport | payload B | magic | packets | rate Hz |
|---|---|---:|---:|---:|---|---:|---:|
| 192.168.1.200 | 192.168.1.102 | 6699 | 6699 | 1200 | `55aa5aa5` | 863,961 | 2879.9 |
| 192.168.1.200 | 192.168.1.102 | 7788 | 7788 | 256 | `a5ff005a` | 15,000 | 50.0 |

## MSOP (point data)
* seq range 0–287 → 288 packets/frame; 3000 frame boundaries
* packets lost (seq gaps): 23
* header timestamp advances once per group of 8 packets (~2.667 ms; 36 groups per frame), so 7 of 8 inter-packet deltas are 0 (median 0.0 us). Per-point time = packet ts + block time_offset (us). Frame period 0.1000 s (min/max [0.09999899996910244, 0.10000099998433143]). [Corrected: an earlier version of this report wrongly said the timestamp was per-frame.]
* sensor clock: 946424.094 → 946724.086 s (not UTC; time since boot ≈ 11.0 days)
* temperature [53, 54] °C

## DIFOP (status / IMU)
* 15000 packets (50.0 Hz); time_sync_status values [0.0]
* mean accelerometer [-0.275, 9.254, 3.458] m/s² (|g| = 9.883)