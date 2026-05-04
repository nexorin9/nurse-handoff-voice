# 数据目录说明

本目录用于存储录音文件和交班记录数据。

## 目录结构

```
data/
├── recordings/          # 录音文件存储
│   └── YYYYMMDD/       # 按日期组织
│       ├── morning/    # 早班录音
│       ├── afternoon/ # 中班录音
│       └── night/     # 夜班录音
└── samples/            # 示例数据
    ├── morning_shift_example.json
    ├── afternoon_shift_example.json
    └── night_shift_example.json
```

## recordings/ 录音文件

录音文件命名格式：`班次_日期_时间_序号.wav`
例如：`morning_20260427_073000_001.wav`

**注意**：实际录音由系统录制生成，示例中的 .wav 文件为文本占位文件。

### 班次说明

| 班次 | 目录 | 时间范围 |
|------|------|----------|
| 早班 | morning | 06:00 - 14:00 |
| 中班 | afternoon | 14:00 - 22:00 |
| 夜班 | night | 22:00 - 06:00 |

## samples/ 示例数据

包含三条班次示例数据，每条示例包含：

```json
{
  "id": "记录唯一ID",
  "patient_bed": "床号",
  "patient_name": null,
  "nursing_focus": "护理重点",
  "precautions": "注意事项",
  "handover_time": "交接时间",
  "shift": "morning|afternoon|night",
  "raw_text": "原始语音识别文本",
  "created_at": "创建时间戳",
  "recorded_by": "录音护士",
  "duration_seconds": "录音时长"
}
```

## 数据保留

录音文件默认保留 7 天，可通过配置修改保留天数。