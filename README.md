# MTGA Draft 17Lands 中文增强版

面向 Windows x64 的非官方中文轮抽助手，基于 [unrealities/MTGA_Draft_17Lands](https://github.com/unrealities/MTGA_Draft_17Lands) 开发。

**[下载最新版 MTGA-Draft-CN.exe](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases/latest/download/MTGA-Draft-CN.exe)**　·　[下载最新版源码](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases/latest/download/MTGA-Draft-CN-source.zip)　·　[版本记录](https://github.com/underthelaoxian-creator/MTGA-Draft-17Lands-CN/releases)

## 初次使用

1. 把 EXE 放在有写入权限的独立文件夹中运行，无需安装 Python 或编译工具。
2. 在程序内选择轮抽系列和赛事，下载对应的 17Lands 数据集。
3. 打开实战悬浮窗，在「补充包」和「实战」页查看中英文牌名、颜色与费用。点击牌名查看卡图与统计。
4. 在「实战」页点击「推荐分」「末见抓位」「上手胜率」或「胜率提升」可切换排序方向。末见抓位越小，表示这张牌平均越早从牌包中消失。
5. 右上角色组菜单默认自动识别。选择「全样本」可查看当前数据集全部色组的胜率，也可指定某一色组。

## 推荐分明细

从 4.40 CN-6 起，点击「实战」页每张牌的分数或「明细」即可查看本次计算。主窗口、侧栏选牌建议和悬浮窗「补充包」页也可直接点击分数。隐藏了分数列时，选中牌后点「推荐分明细」。牌名仍可打开卡图和统计。

- 点「上一张」「下一张」或按左右方向键，按推荐分顺序查看本包不同牌名。明细窗可以缩放和滚动。按 Esc 关闭，下一抓自动关闭。
- 面板依次列出全局基础分、色组与样本修正、包内强牌奖励、施放倍率和实际扣分、舍入后初分、套牌相对修正与最终分。使用估算值、跳过基本地或排除套牌比较时会说明原因。
- 评分沿用 CN-5。表格的色组筛选只改变显示的统计数据。套牌修正取决于本牌增量与可比较牌平均增量的差距，所以增量为正也可能扣分。最终推荐分可以低于 0 或高于 100，不能当作胜率。

## 更新中文增强版

从 CN-5 起，程序每次启动都会在后台分别检查原版和汉化版。打开「工具 → 检查原版与汉化版更新」可查看当前汉化版、最新原版和最新汉化版。若原版领先，程序会提示等待汉化。它只提供本仓库经验证的中文增强版下载，无需安装 Codex。程序访问 GitHub 获取更新清单，确认下载后校验清单的 Ed25519 签名和文件的 SHA-256 摘要。下载完成后可选择是否立即重启。

从 CN-3 起，确认更新并重启后，程序会在同目录保留旧版 .bak 备份，并沿用原文件名和路径，原快捷方式可继续使用。从 CN-1 或 CN-2 升级时，如提示选择旧版，请选择快捷方式指向的 EXE。程序内签名验证与 Windows 代码签名是两套机制。

从 CN-6 起，如果新程序启动失败且 Windows 正在占用文件，回滚会等待文件释放。每次重试前都会核对目标文件，保留同目录的旧版备份。

主分支提供客户端源码和[构建说明](BUILD-CN.txt)。每次发布的对应源码见该版本附件 MTGA-Draft-CN-source.zip。

## 署名

原软件版权归 bstaple1（2022）及 unrealities（2024）所有，保留 [MIT 许可](LICENSE)。第三方商标、卡牌及图像权利归各自权利人所有。本项目与 Wizards of the Coast、17Lands 无官方关联。
