# MTGA Draft 17Lands 中文增强版

面向 Windows x64 的非官方中文轮抽助手，基于 [unrealities/MTGA_Draft_17Lands](https://github.com/unrealities/MTGA_Draft_17Lands) 开发。

**[下载最新版 MTGA-Draft-CN.exe](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases/latest/download/MTGA-Draft-CN.exe)**　·　[下载最新版源码](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases/latest/download/MTGA-Draft-CN-source.zip)　·　[版本记录](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases)

## 初次使用

1. 把 EXE 放在有写入权限的独立文件夹中运行，无需安装 Python 或编译工具。
2. 在程序内选择轮抽系列和赛事，下载对应的 17Lands 数据集。
3. 打开实战悬浮窗，在「补充包」和「实战」页查看中英文牌名、颜色与费用。点击牌名查看卡图与统计。
4. 在「实战」页点击「推荐分」「末见抓位」「上手胜率」或「胜率提升」可切换排序方向。末见抓位越小，表示这张牌平均越早从牌包中消失。
5. 右上角色组菜单默认自动识别。选择「全样本」可查看当前数据集全部色组的胜率，也可指定某一色组。

## 更新中文增强版

从 CN-5 起，程序每次启动都会在后台分别检查原版和汉化版。打开「工具 → 检查原版与汉化版更新」可查看当前汉化版、最新原版和最新汉化版。若原版领先，程序会提示等待汉化。它只提供本仓库经验证的中文增强版下载，无需安装 Codex。程序访问 GitHub 获取更新清单，确认下载后校验清单的 Ed25519 签名和文件的 SHA-256 摘要。下载完成后可选择是否立即重启。

从 CN-3 起，确认更新并重启后，程序会在同目录保留旧版 .bak 备份，并沿用原文件名和路径，原快捷方式可继续使用。从 CN-1 或 CN-2 升级时，如提示选择旧版，请选择快捷方式指向的 EXE。程序内签名验证与 Windows 代码签名是两套机制。

本仓库主页提供下载说明。每次发布的完整客户端源码见该版本附件 MTGA-Draft-CN-source.zip。

## 署名

原软件版权归 bstaple1（2022）及 unrealities（2024）所有，保留 [MIT 许可](LICENSE)。第三方商标、卡牌及图像权利归各自权利人所有。本项目与 Wizards of the Coast、17Lands 无官方关联。
