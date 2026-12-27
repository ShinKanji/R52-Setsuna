# PhotoLCD P1 · 拍照取景反挤压

**实验版，仅限 EOS R5 Mark II 固件 1.3.2，尚未真机验证。** 目标是全画幅 3:2 后屏取景。照片倍率与短片独立，冷启动默认关闭。未适配取景器、触控和对焦框，不给照片文件增加拉伸处理。

## 构建

只接受[原版 V7.4.2 ZIP](https://github.com/UUhiteCat/R52-Setsuna/releases/download/V7.4.2/R52_V7_4_2_FW132.zip)。V7.4.3 的 DGO 预览已占用 P1 的部分内存，不能混用。仓库原有构建流程不受影响。

在仓库根目录用 Python 3.11 或更新版本运行，输出目录须尚未存在。

```sh
python -m pip install ziglang==0.13.0 pyelftools==0.33 capstone==5.0.7
python -m project.photo_desqueeze.build R52_V7_4_2_FW132.zip --out dist/PhotoLCD-P1
```

构建器核对原包、两份启动文件的配对和 SHA-256，再回读输出 ZIP 的 39 个文件。构建过程不操作机身或存储卡。

## 试机

1. 保留能正常开机的原版卡。按[上游说明](https://github.com/UUhiteCat/R52-Setsuna/blob/V7.4.2/docs/2-该插件如何安装.md)先确认备用卡能从 V7.4.2 启动。关机并等待写卡结束，备份两份 BIN 和整个 CFG。将 P1 的两份 BIN 一起替换到备用卡根目录，保留 CFG 和启动标记。
2. 选拍照模式、3:2、后屏和手动对焦。照片拍摄菜单第 1 页「DGO RAW」下方选择「变形镜头还原倍率」。用普通镜头对准圆形，切到 2.00× 后应变为横椭圆，画面上下留边，关闭后应恢复。菜单值仅表示请求的倍率，实际显示路径仍需验证。
3. 若黑屏或 Err70，停止试机，关机并等写入停止后取出所有卡，无卡检查机身，再恢复原版卡或完整备份。机身 BootDisk 开启时，全部插卡都无启动标记可能导致无法开机。
