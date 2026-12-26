# Held-out descriptive tables

Each timing is the median of three observations within one engine, queue, event and policy. These are fixed synthetic cases, not a production event distribution. Milliseconds include measured planning time and exclude initial database/grant setup and first-worker startup. Full times remain in results.json.

| Engine | Queue | Event | Candidate | Threshold | Reactive | Reset each | Source boundary | Fixed pairs |
|---|---|---|---:|---:|---:|---:|---:|---:|
| exec | clustered | unchanged | 1106.45 | 1193.41 | 935.94 | 1360.73 | 1104.23 | 1104.57 |
| exec | clustered | late_A | 1094.07 | 1225.43 | 1618.71 | 1351.07 | 1095.43 | 1096.32 |
| exec | clustered | late_B | 1094.44 | 1221.97 | 1326.69 | 1359.10 | 1091.57 | 1093.47 |
| exec | clustered | late_C | 1091.50 | 1184.95 | 932.80 | 1352.72 | 1103.49 | 1096.47 |
| exec | clustered | mid_A | 1102.06 | 1231.98 | 1055.40 | 1356.68 | 1090.28 | 1097.17 |
| exec | clustered | two_changes | 1084.89 | 1349.27 | 1096.75 | 1345.56 | 1088.79 | 1099.11 |
| exec | reordered | unchanged | 813.72 | 806.85 | 713.58 | 1130.88 | 1135.61 | 887.93 |
| exec | reordered | late_A | 993.46 | 1000.19 | 913.07 | 1129.05 | 1125.65 | 1021.29 |
| exec | reordered | late_B | 930.06 | 921.22 | 1096.68 | 1127.54 | 1125.78 | 1005.39 |
| exec | reordered | late_C | 874.46 | 873.29 | 1175.52 | 1126.04 | 1124.66 | 918.98 |
| exec | reordered | mid_A | 580.46 | 573.97 | 576.67 | 778.27 | 779.97 | 528.12 |
| exec | reordered | two_changes | 617.61 | 614.42 | 614.40 | 648.51 | 649.12 | 618.05 |
| exec | repeated | unchanged | 884.98 | 887.00 | 718.15 | 1130.06 | 1136.90 | 890.03 |
| exec | repeated | late_A | 1002.08 | 996.83 | 1170.92 | 1130.70 | 1155.78 | 958.30 |
| exec | repeated | late_B | 881.81 | 888.25 | 1354.43 | 1124.58 | 1123.87 | 1236.31 |
| exec | repeated | late_C | 1005.97 | 1011.46 | 832.22 | 1124.74 | 1130.77 | 883.94 |
| exec | repeated | mid_A | 1008.78 | 1005.71 | 830.63 | 1131.74 | 1128.15 | 1006.39 |
| exec | repeated | two_changes | 569.96 | 568.81 | 490.33 | 654.50 | 659.86 | 483.40 |
| fork | clustered | unchanged | 977.68 | 1000.12 | 937.30 | 1005.40 | 970.84 | 951.05 |
| fork | clustered | late_A | 957.35 | 978.00 | 1580.30 | 999.04 | 948.58 | 966.90 |
| fork | clustered | late_B | 948.43 | 993.07 | 1241.05 | 977.66 | 941.17 | 940.03 |
| fork | clustered | late_C | 946.79 | 990.24 | 926.88 | 982.77 | 947.76 | 988.97 |
| fork | clustered | mid_A | 969.77 | 1011.98 | 982.17 | 981.76 | 952.97 | 951.54 |
| fork | clustered | two_changes | 949.61 | 987.28 | 940.14 | 973.82 | 960.81 | 931.90 |
| fork | reordered | unchanged | 764.00 | 760.75 | 713.64 | 767.42 | 759.03 | 737.38 |
| fork | reordered | late_A | 750.96 | 761.04 | 835.96 | 753.16 | 755.94 | 780.82 |
| fork | reordered | late_B | 747.82 | 753.88 | 1016.61 | 760.07 | 751.25 | 783.57 |
| fork | reordered | late_C | 755.40 | 754.78 | 1095.56 | 754.71 | 751.29 | 772.10 |
| fork | reordered | mid_A | 482.86 | 482.21 | 496.08 | 479.13 | 484.02 | 457.70 |
| fork | reordered | two_changes | 430.71 | 423.95 | 461.49 | 429.30 | 427.84 | 463.18 |
| fork | repeated | unchanged | 758.18 | 775.99 | 716.56 | 761.81 | 770.37 | 745.28 |
| fork | repeated | late_A | 754.22 | 752.22 | 1115.77 | 754.59 | 762.62 | 810.35 |
| fork | repeated | late_B | 758.86 | 750.25 | 1326.22 | 750.48 | 748.43 | 1012.57 |
| fork | repeated | late_C | 760.53 | 753.30 | 751.72 | 753.08 | 759.43 | 736.35 |
| fork | repeated | mid_A | 765.90 | 751.67 | 761.33 | 750.49 | 755.85 | 771.73 |
| fork | repeated | two_changes | 428.82 | 422.97 | 408.37 | 427.84 | 427.59 | 412.63 |

## Candidate / threshold paired ratios

A ratio below one favors the candidate; above one favors threshold. Each cell is the median of the three within-repeat ratios, not a ratio of medians. This is descriptive, without significance or general-superiority claims.

| Engine | Queue | Unchanged | Late A | Late B | Late C | Mid A | Two changes |
|---|---|---:|---:|---:|---:|---:|---:|
| exec | clustered | 0.927 | 0.889 | 0.896 | 0.920 | 0.895 | 0.804 |
| exec | reordered | 1.009 | 0.993 | 1.010 | 1.001 | 1.011 | 1.005 |
| exec | repeated | 0.996 | 1.005 | 0.993 | 0.995 | 1.001 | 1.002 |
| fork | clustered | 0.960 | 0.984 | 0.948 | 0.956 | 0.958 | 0.965 |
| fork | reordered | 1.004 | 0.982 | 0.998 | 1.002 | 0.995 | 1.021 |
| fork | repeated | 0.977 | 1.007 | 1.014 | 1.008 | 1.012 | 1.004 |

## Frozen cut sets

| Engine | Queue | Candidate | Threshold | Source boundary |
|---|---|---|---|---|
| exec | clustered | [2, 4] | [1, 3, 5] | [2, 4] |
| exec | reordered | [4] | [4] | [1, 2, 3, 4, 5] |
| exec | repeated | [2, 5] | [2, 5] | [1, 2, 3, 4, 5] |
| fork | clustered | [2, 4] | [1, 2, 3, 4, 5] | [2, 4] |
| fork | reordered | [1, 2, 3, 4, 5] | [1, 2, 3, 4, 5] | [1, 2, 3, 4, 5] |
| fork | repeated | [1, 2, 3, 4, 5] | [1, 2, 3, 4, 5] | [1, 2, 3, 4, 5] |

## Authorized work

Counters sum three repeats for each row. Every completed report is either preserved or repaired. Revoked-source tasks are canceled.

| Engine | Queue | Event | Candidate preserved / repaired | Threshold preserved / repaired | Authorized each |
|---|---|---|---:|---:|---:|
| exec | clustered | unchanged | 18 / 0 | 18 / 0 | 18 |
| exec | clustered | late_A | 12 / 0 | 9 / 3 | 12 |
| exec | clustered | late_B | 12 / 0 | 9 / 3 | 12 |
| exec | clustered | late_C | 12 / 0 | 12 / 0 | 12 |
| exec | clustered | mid_A | 12 / 0 | 9 / 3 | 12 |
| exec | clustered | two_changes | 6 / 0 | 6 / 0 | 6 |
| exec | reordered | unchanged | 18 / 0 | 18 / 0 | 18 |
| exec | reordered | late_A | 3 / 9 | 3 / 9 | 12 |
| exec | reordered | late_B | 9 / 3 | 9 / 3 | 12 |
| exec | reordered | late_C | 6 / 6 | 6 / 6 | 12 |
| exec | reordered | mid_A | 9 / 3 | 9 / 3 | 12 |
| exec | reordered | two_changes | 3 / 3 | 3 / 3 | 6 |
| exec | repeated | unchanged | 18 / 0 | 18 / 0 | 18 |
| exec | repeated | late_A | 3 / 9 | 3 / 9 | 12 |
| exec | repeated | late_B | 12 / 0 | 12 / 0 | 12 |
| exec | repeated | late_C | 9 / 3 | 9 / 3 | 12 |
| exec | repeated | mid_A | 9 / 3 | 9 / 3 | 12 |
| exec | repeated | two_changes | 6 / 0 | 6 / 0 | 6 |
| fork | clustered | unchanged | 18 / 0 | 18 / 0 | 18 |
| fork | clustered | late_A | 12 / 0 | 12 / 0 | 12 |
| fork | clustered | late_B | 12 / 0 | 12 / 0 | 12 |
| fork | clustered | late_C | 12 / 0 | 12 / 0 | 12 |
| fork | clustered | mid_A | 12 / 0 | 12 / 0 | 12 |
| fork | clustered | two_changes | 6 / 0 | 6 / 0 | 6 |
| fork | reordered | unchanged | 18 / 0 | 18 / 0 | 18 |
| fork | reordered | late_A | 12 / 0 | 12 / 0 | 12 |
| fork | reordered | late_B | 12 / 0 | 12 / 0 | 12 |
| fork | reordered | late_C | 12 / 0 | 12 / 0 | 12 |
| fork | reordered | mid_A | 12 / 0 | 12 / 0 | 12 |
| fork | reordered | two_changes | 6 / 0 | 6 / 0 | 6 |
| fork | repeated | unchanged | 18 / 0 | 18 / 0 | 18 |
| fork | repeated | late_A | 12 / 0 | 12 / 0 | 12 |
| fork | repeated | late_B | 12 / 0 | 12 / 0 | 12 |
| fork | repeated | late_C | 12 / 0 | 12 / 0 | 12 |
| fork | repeated | mid_A | 12 / 0 | 12 / 0 | 12 |
| fork | repeated | two_changes | 6 / 0 | 6 / 0 | 6 |
