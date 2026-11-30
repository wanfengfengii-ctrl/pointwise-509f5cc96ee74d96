# 单章听程与整带换编

普通发布仍用 README.md 中的接口。听程从已有发布中的一章开始，锁定该章及其定稿。`cursor` 是已领取前缀的排他句位，从 0 起，领完一条 `[start,end)` 的整带后到 `end`。首次领音在服务端持久成立时算领到。访客未收到响应，可用原单复领。

## 听程接口

请求和响应使用 JSON，沿用原接口的标识符和错误格式。数值标识符由服务生成。下表的 `{id}` 是 `listen_id`。成功返回 200。

| 方法与路径 | 请求及结果 |
| --- | --- |
| `POST /listens` | `release_id, chapter_id`。从该发布已包含的章节开听，返回 `listen_id, cursor`。 |
| `POST /listens/{id}/offer` | 空对象。返回 `offer_id, decision_id, start, end`。同一听程只留一张有效候领单。候领期间再次申请，返回同一张单。到章尾后申请返回 `{"status":"complete"}`。 |
| `POST /listens/{id}/take` | `offer_id`。首领成功返回 `offer_id, decision_id, recording_id, start, end, audio_base64`，其中音频为原始 WAV。已领单重投返回同一结果，句位和实领记录均不增加。已放弃或换编停用的单不能首次领取，返回 409。 |
| `POST /listens/{id}/drop` | `offer_id`。放弃当前仍有效的候领单，返回 `offer_id, cursor`。句位保持原值。 |
| `POST /listens/{id}/switch` | `adoption_ids` 为 `/adopt` 返回的决定号数组。换编成功返回 `switch_id, policy, cursor`。每听程至多成功换编一次，再办返回 409。 |
| `GET /listens/{id}` | 返回 `listen_id, release_id, frozen_id, chapter_id, cursor, policy, switch_id, offer, takes`。未换编时 `switch_id` 为 `null`，无候领时 `offer` 为 `null`，否则与候领单同形。`takes` 按实领顺序列出首执索引，每条含 `offer_id, decision_id, recording_id, start, end`。 |

未知听程、开听时找不到发布或发布内章节、领放时找不到本听程的单号，返回 404。查询、继续办理和原单复领均可在同库重开后使用。

## 换编资格

候选须为同一定稿、同一章的有效整带采用。未采用、错章、错定稿或不可用的采用返回 422。候选允许重叠。用到的整带须在所走尾程上按原句序连续相接，从应保证的句位到章尾没有缺口或重叠。章尾的空尾程可办。换编后发新单，只能选择从当前句位起、领取后仍能接到章尾的新候选。换编失败不改变原听程或候领单。

公开并使用一种 `policy`。采用 `replace_offer` 时，换编成功即停止当时未首领的旧候领单，只需保证从当前已领句位接到章尾。采用 `keep_offer` 时，该旧单仍可领取或放弃，换编时须保证旧单放弃后和首次领成后的两个句位都能接到章尾。当时没有候领单时，两种口径都从当前已领句位核定。首领与换编相遇时，结果必须符合两项业务实际成立的先后。已首领的旧单仍按原执复领。

## 样例

`samples.listen_fixture.prepare(client)` 通过原接口准备同一定稿 C1 的两句及四条不同的 PCM WAV。普通发布含 `old-a` [0,1) 与 `old-b` [1,2)。另外两条采用为 `new-ab` [0,2) 与 `new-b` [1,2)。返回的字典保留每条采用号、原录音号、范围和音频，可直接比对领取结果。

拿到 `old-a` 的候领单但尚未领取时，编辑提交 `new-ab` 和 `new-b`。按 `replace_offer` 办理时，旧单失格，可重新领到 `new-ab`。按 `keep_offer` 办理时，放弃旧单后可领 `new-ab`，首领旧单后则可领 `new-b`。旧 A 已领时，若只提交 `new-ab`，应拒绝换编并仍可领原 `old-b`。旧 A 尚未领时，若只提交 `new-ab`，按 `replace_offer` 可换编，按 `keep_offer` 须拒绝。可另开一个没有候领单的听程，交 `old-a` 与 `new-ab`，下张新单应给能独立到章尾的 `new-ab`。

## 运行

从仓库根目录使用 Python 3.11 或更新版本。`.pointwise-runtime.json` 声明本地 API 启动、就绪、核验与演示命令。`python3 -B check_project.py` 运行原回归，`python3 -B -m samples.listen_fixture` 走 HTTP 建立上述样例，并核对普通发布的边界及历史音源。完成听程后，核验和演示应实际办理换编及领音，并保留原回归。
