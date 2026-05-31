# 休息提醒助手

轻量级 Windows 桌面定时提醒应用，提醒你喝水、站起来活动、远眺护眼。

## 功能

- 自定义提醒名称和间隔时间
- 三种提醒方式，可单独开关：
  - 声音提示
  - Windows 系统通知（Toast）
  - 弹窗提醒（支持「稍后提醒」5 分钟后再响）
- 系统托盘常驻，关闭窗口最小化到托盘
- 配置自动保存到本地 `config.json`
- 默认提供「喝水」「站起来活动」「远眺护眼」三条示例

## 安装

```bash
pip install -r requirements.txt
```

## 启动

```bash
python reminder.py
```

或双击 `启动提醒助手.bat`，无黑框启动。

## 截图

启动后主界面可管理所有提醒，点击「启动」开始计时，到时间自动触发提醒。

## 配置

配置文件 `config.json` 在首次运行时自动生成，也可手动编辑：

```json
{
  "reminders": [
    {
      "enabled": true,
      "name": "喝水",
      "interval_minutes": 30,
      "use_sound": true,
      "use_toast": true,
      "use_popup": true
    }
  ]
}
```

## License

MIT
