# MTGA Draft AI · 本地试用版

基于中文增强版 4.41 CN-7 的独立开发分支，非原作者发布。保留原版补充包、实战、统计、牌池、组牌及数据下载功能。

## 第一次使用

1. 将 MTGA-Draft-AI.exe 和 ai-data 文件夹放在同一个可写目录。只运行自己信任的构建和资源。AI 资源不包含在 Git 中。
2. 按原版流程启用 Arena 详细日志，选择对应系列和 PremierDraft，下载原版 17Lands 数据。建议在开轮抽前启动客户端并打开实战悬浮窗。
3. 点击「AI」启动本次悬浮窗的本地分析和记录。三模型同时计算，默认显示 N21，可切换 JEPA-D 和 JEPA-BD。前三名带星，百分数是模型估计的历史选择倾向，不表示胜率或正确概率。原版推荐分明细只解释原版评分。
4. 在本场结束前保持悬浮窗开启。切换其他页仍会记录，退出悬浮窗后停止。第九抓起只记录真实历史，不做预测。历史不完整、卡牌无法识别、已选牌或不支持的赛事均不出新建议。中途打开无法补回未观察抓位的模型输出。
5. 点击「复盘与评价」，选场次、包号-抓次和模型，评价该模型首选，可在备注里填写其他合理选择。每次点「保存评价」保存当前一项。可在下一次打开客户端时继续复盘。

## 数据边界

AI 页仅支持八人单抓 PremierDraft。现有 24 个统计包为 BLB、BRO、DFT、DSK、EOE、FDN、FIN、HOB、KTK、LCI、LTR、MH3、MKM、MOM、MSH、NEO、ONE、OTJ、PIO、SIR、SNC、SOS、TDM、WOE。训练和三系列外测使用成熟期统计。新系列需要配套的模型统计文件，仅下载原版数据不会新增 AI 支持。未知编号尝试使用客户端解析到的英文牌名。请勿在不允许外部辅助的赛事中使用。

AI 分支不会替玩家操作或上传复盘。ai-reviews 下每场一份 JSON（牌包、实拿、模型倾向及首次计算时选中的模型），另有 .feedback 文件保存评价。文件名使用轮抽标识的摘要。切换模型后首次计算标签不变，不能用其证明玩家实际看到了哪条建议。回放受日志完整性限制。请保管好自己的记录。上游原有网络请求、数据更新和日志机制仍保留。如收到原版程序更新提示，接受替换会回到原版，建议试用期间保留这个独立目录。

## 开发和复核

- 源码运行时 ai-data 放在 main.py 旁。使用原版 BUILD-CN.txt 的依赖，在仓库根目录运行 python main.py。Windows 试用包用独立 Python 3.12 环境构建。
- ai-data/models.npz 存放三个推理网络和归一化参数，按系列命名的 .npz 存放单卡、双牌、三牌统计与映射。研究项目根目录下的 src/export_client_ai.py 可从本地 PD21 实验产物导出资源，src/check_client_ai.py 对照研究版的真实样本。客户端运行不需要 PyTorch。
- 执行 python -m unittest test_draft_ai test_score_details test_live_picks test_dual_update test_cn_install test_cn_release，再运行 python check_ai_overlay.py。完整测试要求 SOS 资源包。执行 python -m PyInstaller --noconfirm main.spec 后将产物与 ai-data 一起放入单独目录。
- 本地测试包括 41 项单元测试、合成牌包的界面交互、三个留出系列的 216 抓离线回放与打包程序 --smoke-ui。尚未验证玩家真实 MTGA 对局。
