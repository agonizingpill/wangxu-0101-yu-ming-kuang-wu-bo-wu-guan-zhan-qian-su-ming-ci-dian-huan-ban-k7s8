# 导览和交接

## 名称的来源

标准矿物名称属于基本登记。俗名逐词登记出处、地域和展厅。局部俗名可覆盖更宽范围的俗名，标准标签始终有保留所有权。签发前先检查以下证据。

- 每个新增词被明确接受或拒绝。
- 同范围的相同归一拼写由一类矿物所有。
- 实体展签复核单记录的内容摘要等于当前候选版的摘要。
- 该草案源自现行版，且现行版没有被另一个签发替代。

发布后通过传承链回读签单。候选版仅两个馆内工位可见。旧签单照常存档，公开搜索使用现行签单。

## 如何解释一次访客查询

文本先做 Unicode NFKC、大小写和词元边界归一。中文允许连接词元，西文不跨单词内部找近似拼写。最长词条片段优先，退休词仍能识别为历史字样，但不指向矿物或更短词条。明确选了地域和厅时用适用范围。多种可能所有权时输出澄清范围及各自矿物代码。

识别后以当前展柜投影查实际标本。签名停展、闭厅、待过封和库存标本都不出在线方向。有多件时优先永久馆藏，再按厅柜号和标本号稳定排序。实际查询保存现行词典版、每个命中柜位的更新序列和柜位，预览只返回拟结果。使用旧单时历史仍可查，现场指引会复核词典、标本所在柜及展厅开放状态。

## 旧查单的换版复核

词典换版不再要求前台把没受影响的指引单一并重打。拿到查单号后调用 `query-slip`（别名 `read-slip`、`slip-recheck`、`recheck-slip`、`query-lookup`、`read-lookup`、`audit-slip`、`lookup-evidence` 等），接口返回**原单**（冻结的原问句、地域、展厅、词典版与完整结果）和**失效依据**：

```sh
python3 -m app call query-slip --role operator --body '{"request_id":"ASK-V01"}'
python3 -m app call query-slip --body '{"slip_ref":"SIGN-V01"}'
```

复核用原问句、原地域和原展厅，沿查单签发版的前驱链逐版重跑识别（从查单当时的签发版到现行版）：

- 每版都**唯一指向原矿物**，且标本自查单起没有移柜、所在厅没有闭过，结论为 `valid`：旧查单仍可打印，已发指引单 `directions_usable=true` 照用。
- 任一版出现**改指**（`edition_redirect`）、**歧义**（`edition_ambiguous`）或**未识别**（`edition_unrecognized`），或标本发生**移柜**（`cabinet_move`，含只开始未验封、移回原柜）、展厅发生**闭厅**（`hall_closed`，含已重开），结论为 `invalid`，失效依据逐条带出版本、序列和证据；之后即使改指恢复、名称重新收录、标本移回或展厅重开，旧单仍作废，必须用原问句、地域和展厅重新查。
- 签版按前驱链定生效先后，移柜、闭厅按 `catalog_operations.sequence` 定生效先后；同一刻提交的事件也按这套有效顺序判定，不看提交时钟。
- 原单证据不全（例如原查询本身多地歧义、没有唯一原矿物）时结论为 `evidence_incomplete`，`action=requery_with_context`，提示带齐地域和展厅重查。

`print-directions` 对同一 `request_id` 的重复打印（如打印超时重试）幂等：相同 `accession` 与 `slip_ref` 直接返回原指引单，不新增记录；不同打印行返回 `slip_already_issued` 冲突。带 `Idempotency-Key` 的重试仍由传输层回放已存结果。`read-directions` 的 `still_current` 保持严格的“打印时点投影是否与当前完全一致”口径；换版后的宽松沿用以 `query-slip` 的链复核结论为准。

## 常用命令

```sh
python3 -m app call browse-cabinets --body '{"hall":"NORTH-HALL"}'
python3 -m app call search --body '{"request_id":"ASK-V01","query":"lamp crystal","expected_edition":"GLOSS-01"}'
python3 -m app call print-directions --role operator --body '{"request_id":"ASK-V01","accession":"JG-F01","slip_ref":"SIGN-V01"}'
python3 -m app call read-directions --body '{"request_id":"ASK-V01"}'
python3 -m app call query-slip --role operator --body '{"request_id":"ASK-V01"}'
```
