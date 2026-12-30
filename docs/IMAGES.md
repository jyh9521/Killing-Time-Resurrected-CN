# 图片清单和做法

所有图片都在构建时从玩家自己的游戏文件生成，仓库里只有笔画数据、坐标和处理步骤，没有游戏素材。做法写在 `tools/images.py`、`tools/lettering.py` 和 `tools/repair.py`。

## 处理步骤

1. 找出原文笔画，只把笔画和它的阴影标成要修补的区域。
2. 重建原文下面的画面：
   - 同一底图在游戏里有干净版本时，直接取用：墓碑用空白石材 314 号贴图，圣器的金色铭牌由十种圣器的同一位置互相补全：每个像素只取没有字、也不挨着字的那几张。
   - 柔和渐变的表面（标题铭牌、卷轴）用周围像素推出曲面，再补上原图的细颗粒。低清标题图的底板取自修好的高清图，缩小后再按周围像素校色。
   - 木板、纸片、插画用 LaMa 修复模型重画。
3. 按原图的材质画中文，再压回原来的光影。手写标签的字是逐笔手绘的，笔画粗细、墨色和磨损照原字来；纸张撕破的地方保留原样，字在破口处断开。
4. 只重新压缩有变化的 4×4 像素块，其余部分和各级缩小图保持原样。

## 已汉化

| 图片 | 原文 | 中文 | 字体或画法 |
|---|---|---|---|
| `graphics/TitlePic_0000`，含 `lowres` 版 | KILLING TIME | 杀戮时刻 | 手绘笔画，亮片材质取自原字 |
| `graphics/key_art` | KILLING TIME RESURRECTED | 杀戮时刻 重生 | 手绘笔画 |
| `vault/logo` | KILLING TIME | 杀戮时刻 | 手绘笔画，只留红色光晕 |
| `gfx/warning` | 英文健康提示 | 光敏性警告 | Noto Sans SC，其他语言不变 |
| `graphics/AutoMapShp_0001`，含 `lowres` 版 | Vessels / Keys | 圣器 / 钥匙 | 站酷庆科黄油体 |
| `graphics/ToSelect_0002`–`0008`、`0010`–`0012` | LEGS、CHEST 等 10 种 | 腿、胸、口、臂、眼、手、耳、背、心、鼻 | 霞鹜漫黑，刻字效果 |
| `graphics/AutoMapShp_0019`–`0025`、`0027`–`0029` | 同上 | 同上 | 同上，约 8 像素高 |
| `sprites/3DO/TessObject*`（白色除外） | 同上 | 同上 | 同上 |
| `KeyRsvp_00_0`（4 份） | RSVP | 请柬 | 马善政毛笔楷书 |
| `sprites/3DO/Grain1`、`Grain2` | GRAIN | 谷物 | 手绘圆头粗笔，跟随标签的透视 |
| `sprites/3DO/ShotGunAmmo1`、`ShotGunAmmo2`、`PistolAmmo2` | DANGER、EXPLOSIVES | 危险、炸药 | Noto Sans SC |
| `hires/25`、`28` | FRAGILE、GLASS（残破） | 易碎、玻璃 | 手绘笔画，在破口处断开 |
| `hires/48` | SOLD | 已售 | 手绘笔画，描边不匀、有磨损 |
| `hires/38`、`438` | GIFTS | 礼品 | 手绘笔画，在破口处断开 |
| `hires/497` | SPECIAL DELIVERY | 特快专递 | 霞鹜漫黑 |
| `hires/546` | JAN. 12 | 1月12日 | 手绘笔画 |
| `hires`、`textures` 的 502、505、507、509 | LYDIA、DUNCAN、BYRON、ROBERT | 莉迪亚、邓肯、拜伦、罗伯特 | 站酷庆科黄油体，低清版用缝合像素字体 |
| `hires`、`textures` 的 315–334、747、748，以及 3DO TC 的 1290–1293 | R.I.P. | 安息 | Noto Serif SC，低清版用缝合像素字体 |

墓碑上的姓名是制作人员的名字，和制作人员名单一样保留原文。

## 保留原样

| 图片 | 原因 |
|---|---|
| `HighScorePic`、`LoadGamePic`、`OptionsPic`、`PlayNamePic`、`SaveGamePic`、`KillingLogo_0000`、`ConfigArt_*`、`LogicLogo`、`LoadSave` | 主程序和菜单文件里没有引用 |
| `TitlePic_0000_DE/ES/FR/IT` | 其他语言专用 |
| `hires/436`、`440`、`443`、`537`、`538`、`539`、`540`、`545`、`547`、`64`、`13`、`120` | 涂鸦式的假字或只剩碎片，读不出内容 |
| `hires/65` 酒桶铜牌 | 年份 1903 可读，第二行认不出是什么词 |
| 木箱、弹药盒、粮袋和圣器的低清版本 | 字只有几个像素，原文也无法辨认 |
| 弹药盒上的 XX、门牌罗马数字 XV 和 XX、古埃及象形文字 | 是符号，不是英文 |
| 收藏室里的历史素材和扫描件 | 作为资料保留，标题和说明已经翻译 |
