# 柳桥口述导览录音台

编辑把社区讲解稿编成章节并定稿，录音员领固定句范围并提交一条原带。审听员核定原带对指定定稿的整条使用资格。值班员发布按章播放的导览，访客可查领固定清单和原音源。

## 运行

```text
python3 -B -m app.guide.delivery --database workbench.sqlite3 --port 8765
python3 -B check_project.py
python3 -B -m samples.demo
```

使用 Python 3.11 标准库，从仓库根目录运行。服务仅监听 `127.0.0.1`。数据库初始化可重复执行，保留已录入的业务数据。回归入口由控制台在物化时提供。演示在独立临时目录启动本机 HTTP，执行定稿、领录、重切、交录、审听、发布及历史取源，断言后输出业务实测。

## 请求约定

POST 请求传 UTF-8 JSON 对象，成功返回 HTTP 200 和 JSON 对象。整数标识符为接口生成的正整数。稿号、章号及录音员提供的收件号由字母、数字、点、下划线和连字符组成，首字符为字母或数字，长度为 1–80。章位、句位和区间均从 0 起算，`end` 为不含尾端。未知记录返回 404。字段和请求格式错误返回 400，稿头、取消或收件参数冲突返回 409，业务输入不合格返回 422。错误对象为 `{"error":"错误码","message":"说明"}`。

| 方法与路径 | 请求及结果 |
| --- | --- |
| `POST /drafts` | `draft_id, edits`。创建稿和初始修订。 |
| `POST /drafts/{draft_id}/revisions` | `parent_revision, edits`。提交完整编辑批次。 |
| `GET /drafts/{draft_id}` | 读取活动修订号。 |
| `GET /revisions/{revision_id}` | 读取提交后的章句、段长度和本批编辑事实摘要。摘要记录动作、涉及章节和数量或段界。 |
| `POST /freeze` | `draft_id, revision_id`。从该稿的一份已提交修订取得定稿号。 |
| `GET /fixed/{frozen_id}` | 领取定稿的固定章序、句序、段界和出处。 |
| `POST /issue` | `frozen_id, start, end`。两端各为 `{"chapter":"C1","index":0}` 形状。返回固定领录单。 |
| `GET /briefs/{brief_id}` | 领取原领录正文、范围、定稿号及取消状态。 |
| `POST /briefs/{brief_id}/cancel` | 空对象。取消后新收件返回 `brief_cancelled`。重复取消返回原取消状态。 |
| `POST /submit` | `brief_id, receipt_id, audio_base64`。同收件号同领录和同字节复领固定收件。异参返回 `receipt_conflict`。 |
| `GET /receipts/{receipt_id}` | 读取固定收件和按登记顺序排列的审听决定。 |
| `GET /receipts/{receipt_id}/audio` | 领取原录音号、媒体类型和原始 WAV 的 Base64。 |
| `POST /adopt` | `receipt_id, frozen_id, passed`。`passed` 是布尔审听结论。返回独立决定号和 `adopted` 或 `rejected`，拒签有原因。 |
| `GET /decisions/{decision_id}` | 读取原决定及成功采用的范围。 |
| `POST /release` | `frozen_id, chapters, adoption_ids`。显式选择待发布章和采用号，次序按定稿排列。 |
| `GET /releases/{release_id}` | 读取固定定稿、原件、覆盖范围和播放时间轴。 |
| `GET /releases/{release_id}/audio/{recording_id}` | 领取该发布实际使用的原音源。 |

### 编辑批次

首次建稿的最小请求示例。

```json
{"draft_id":"liuqiao","edits":[{"op":"add_chapter","chapter":"C1","at":0,"title":"老渡口","texts":["前面是石阶。","请看旧渡牌。"],"segments":[2]}]}
```

- `add_chapter` 接收 `chapter, at, title`，可选 `texts, segments`。默认无句，非空文本默认编为一段。每章的段长度为正整数，长度总和等于句数。空章的段长度列表为空。
- `move_chapter` 接收 `chapter, at`，位置按移除该章后的章序解释。
- `resegment` 接收 `chapter, segments`。只改段界。
- `insert` 接收 `chapter, at, texts`，新增非空连续文本和独立出现。`replace` 接收 `chapter, at, text`，保持该位置的出现身份并更改文字。`delete` 接收 `chapter, start, end`。
- `move` 和 `copy` 接收 `chapter, start, end, to_chapter, at`。移动的插入位置按取出后解释，复制按当时目标章解释。移动保留出现，复制分配新出现。拼接处保留两侧的段片和插入范围的内部段界，可进一步重切。

批内按顺序应用编辑，任一项无效则整个批次失败。已提交修订及其定稿保持固定。领录资格绑定原句出现。即使只重切成多个段，只要领录各句在目标稿仍同章、原序、连续、原文一致，原件便可整条采用。已通过审听的请求仍可能因稿件不相容拒签。拒签可查且原收件可领，重新审听会登记新决定。

### 量测及发布

收件支持经典整数 PCM WAV，采样位宽为 8、16、24 或 32 bit。采样率和声道数必须为正数，头部的帧宽、字节速率、数据长度和实收帧须一致，空录音和截断件不受理。收件保留原始字节，毫秒数为 `frames * 1000 // sample_rate`。录音按整条使用。

待发布的每句须由一条有效采用恰好覆盖一次。缺口、重复覆盖及错稿采用返回 `invalid_coverage`。起点为同章前序原件的毫秒数之和。演示使用 8000 Hz、3200 帧和 5200 帧的两条旁白，起点 0、400 毫秒，章长 1050 毫秒。第二章的 800 帧原件独立从 0 起算。导览快照保存定稿及原件引用、章节顺序和时间轴，后续改稿、失败发布和服务重开后，仍可按原发布号原样领取。
