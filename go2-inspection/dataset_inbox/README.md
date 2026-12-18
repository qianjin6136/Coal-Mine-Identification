# U 盘离线数据收件箱

每轮导入前先移走上一轮内容，再把树莓派导出的三个目录复制到这里：

```text
dataset_inbox/
├── gas/       # 中文七列 CSV
├── thermal/   # thermal_YYYYMMDD_HHMMSS_ffffff_NNNNNN.png
└── visible/
    ├── rgb1/color_YYYYMMDD_HHMMSS_ffffff.jpg
    └── rgb2/color_YYYYMMDD_HHMMSS_ffffff.jpg
```

气体 CSV 表头必须是 `时间、编号、CH4(%LEL)、O2(%VOL)、CO(ppm)、H2S(ppm)、状态`。可见光请保留两路子目录，仍兼容旧版直接放在 `visible/` 的照片。热像 PNG 必须包含 `thermal_stats_v1`。每张超过 45℃ 的热像独立输出。

不要放入抓拍包目录或 `metadata.json`，也不要使用秒级热像名、英文旧 CSV 或其他历史输入格式。复制完成后在工作台扫描收件箱、预检并确认识别；任务完成前不要增删文件。

上位机不会修改或删除这里的原文件。导入副本保存在 `runtime_data/imported_batches/<batch_id>/`。
