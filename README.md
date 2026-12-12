# agent-coord

> 本项目改自 **数字生命卡兹克**（[@KKKKhazix](https://github.com/KKKKhazix)）的 [agent-cast](https://github.com/KKKKhazix/khazix-skills/tree/main/agent-cast)。核心设计和大部分代码都出自原作，感谢原作者开源。这里是个人修改版，不是官方版本，改了什么见[和原版的区别](#和原版的区别)。

让你正在用的 AI 编程助手，随时叫电脑上装的其他 AI 过来配合：一起独立出方案、帮着挑毛病、接一块活去写，或者改完代码审一遍。

你只管像平时一样开口。找谁、怎么交代、回来怎么核对，主助手自己会处理好。

前提很简单：想叫来配合的 AI 工具，得先在电脑上装好它的命令行版本并登录好（只有网页版的不行）。

## 和原版的区别

- **记账**：记下每次叫了谁、花了多久、用了多少 token，不记聊天内容和代码。
- **审改动更省**：自动跳过锁文件、压缩后的代码这类工具生成的文件，并告诉你跳过了哪些。
- **只看不改更稳**：Codex 用只读沙箱，其他工具只拿到一份用完即删的临时副本。
- **合并原版更新**：`update.py` 把原版的新改动合进来，先跑测试，装之前自动备份。

## 平时怎么用

直接按日常说话的方式提需求就行：

- **“这个方案也让 Gemini 独立出一份”** — 它不看当前方案，各出各的思路；主助手核对完合出一份给你。
- **“让 GPT 看看我的方案”** — 帮忙查查漏洞和风险，说说换它会怎么做。
- **“这块交给 Codex 来做”** — 给它一个干净的独立副本干活，不碰你当前的文件，验收没问题再合进来。
- **“让 GPT 审一下刚才的改动”** — 自动带上未提交的改动，按轻重列出问题，主助手回代码核实后再处理。
- **“问问 Gemini 怎么看”** — 卡壳或拿不准时，随口听听另一个模型的意见。
- **“让 GPT 和 Gemini 都看看我的方案”** — 两个模型同时独立看，互不干扰，主助手对照核实后一起汇报。

无论你主力用的是 Claude Code、Codex 还是 Antigravity，电脑上装的其他工具都能随时叫来配合。国产工具（Kimi Code、通义千问、DeepSeek Harness、ZCode、MiniMax、CodeBuddy）和开源工具（OpenCode、Hermes、OpenClaw、pi）也一样支持。哪怕电脑上只装了一个工具，它也会另开一段全新对话换个视角再查一遍。

## 安装

需要 Python 3.9+ 和 git。把仓库克隆到你所用工具的全局 skill 目录，用几个工具就装几处：

```bash
# Claude Code
git clone https://github.com/Ven0304/agent-coord.git ~/.claude/skills/agent-coord
# Codex
git clone https://github.com/Ven0304/agent-coord.git ~/.codex/skills/agent-coord
# Antigravity
git clone https://github.com/Ven0304/agent-coord.git ~/.gemini/config/skills/agent-coord
```

配置共用一份，在 `~/.config/agent-coord/`。

自己改了源码，运行 `python update.py deploy`：先跑测试，通过了再装到上面这些已经装过的地方，旧版自动备份（留最近 3 次）。别处那份要是也被单独改过，会停下来提醒，不会直接盖掉。

原版出了新版本，对助手说“更新一下 agent-coord”就行：它先用 `python update.py check` 看改了什么，跟你说清楚，你同意后再合进来。两边都改过的地方合不了时，什么都不会装。

装好后如果当前对话还没识别到，新开一段对话再试就行。

第一次用时，脚本会自动花不到 1 秒扫描你电脑上装了哪些工具，不用手动填路径，也不用提前挨个测试，用到谁直接叫就行。如果某个工具还没登录，照提示登一下再试就可以了。

## 改设置、自定义场景和二次开发

装完不是固定的，怎么顺手怎么调：

**1. 随时改默认设置和模型**

直接跟助手说就能改，平时不指定时各工具会用自己的默认模型，厂商换代也不用折腾：

- “看看现在默认都是怎么安排的”
- “以后审改动默认找 Gemini”
- “出方案时让 Gemini 用最强的模型，想仔细一点”
- “这次让 GPT 用最强的模型看一下”（只管这一次，不改默认）
- “看看 Gemini 有哪些模型能选”
- “帮我重置 agent-coord 的设置”
- “最近叫别的 AI 花了多少时间和额度”

**2. 自定义你自己的场景**

内置了出方案、看方案、派活、审改动、随便问五个场景。你也可以在 `~/.config/agent-coord/scenes/` 下放一个自己的 Markdown 文件，比如加一个“审文案”或“查安全”的专属场景，以后升级 skill 也不会被覆盖。

**3. 接入自己的 Agent 或做二次开发**

如果你有自己写的 Agent、没在内置列表里的命令行工具，或者想把 Claude Code / OpenCode 接到国产模型和其他接口上，只要说一声“我装了某某，帮我接进来”，或者直接按 [references/extend.md](references/extend.md) 里的说明扩进去就行。

## 支持哪些工具

只需 Python 3.9+，没有任何第三方依赖。配置、自定义场景和用量记录存在 `~/.config/agent-coord/`，里面不存密钥。用量记录只有时间、成员、场景、耗时和 token 数，不含聊天内容和代码，最多留 1000 条。

内置 15 个工具的自动识别（沿用原版，登记在 `agents.json`）：

- **直接调用命令行**：Codex、Claude Code、Antigravity、智谱 ZCode（需先装好桌面应用）、OpenClaw（每次新开一轮，不支持续聊）
- **通过 ACP 协议接入**（内置轻量客户端）：Gemini CLI、Grok Build（原 Cursor）、OpenCode、Hermes Agent、pi（需另装 `pi-acp`）、DeepSeek Harness、CodeBuddy、Qwen Code、Kimi Code、MiniMax Code

**实测情况**：原作者在 macOS 上实测过全部 15 个工具。这个修改版只在 Windows 11 上实际调用过 Codex 和 Antigravity，其他工具和系统改动后还没有真机验证，遇到问题欢迎提 issue。Windows 若无 `python3`，助手会自动改用 `python` 或 `py -3`。

## 机制与边界（技术说明）

- **主助手负责核实和拍板**：另一个模型返回的结论都当作线索，主助手会对照真实代码核实后再采纳。
- **只看不改的场景有两层保护**：Codex 用它自带的只读沙箱；其他工具没有各系统都靠得住的只读模式，就给一份临时副本，用完即删，原项目不会被顺手改到。副本里没有依赖目录和被 git 忽略的文件。结束后还会比对原目录有没有变动。这挡得住误改，挡不住存心使坏：对方仍以你的身份运行，**不要拿来审来历不明的外部代码或陌生仓库**。
- **派活前检查干净目录**：当前工作区有未提交改动时会拦住，由主助手先准备独立的干净副本交给对方，改完验收后再合并。
- **防空转与防递归**：被派出的子助手禁止继续往下派；自动跳过当前正在使用的主助手；审改动会自动附上未提交的变更和新建文件，锁文件、压缩后的代码这类工具自动生成的文件只列名字、不附内容（说“这次全都审”就连它们一起附上）；看方案与审改动默认最多两轮；某个工具失败后会短时间冷却避免反复撞墙。
- **配置里不存密钥**：需要单独配置接口密钥或长期凭据时，写在自己保管的环境文件里，配置只记录文件路径。

不想用了直接让助手删掉这个 skill 目录即可；想连配置一起清干净，顺便删掉 `~/.config/agent-coord/`。

## 致谢

感谢 **数字生命卡兹克**（[@KKKKhazix](https://github.com/KKKKhazix)）创作并开源 [agent-cast](https://github.com/KKKKhazix/khazix-skills/tree/main/agent-cast)。如果这个项目对你有用，也请去给[原仓库](https://github.com/KKKKhazix/khazix-skills)点个 star。修改版里的问题请提到本仓库，不要打扰原作者。

## 协议

沿用原版的 [MIT 协议](LICENSE)，保留原作者的版权声明。
