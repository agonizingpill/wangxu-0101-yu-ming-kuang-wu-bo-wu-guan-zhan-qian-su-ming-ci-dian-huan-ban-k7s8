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

## 常用命令

```sh
python3 -m app call browse-cabinets --body '{"hall":"NORTH-HALL"}'
python3 -m app call search --body '{"request_id":"ASK-V01","query":"lamp crystal","expected_edition":"GLOSS-01"}'
python3 -m app call print-directions --role operator --body '{"request_id":"ASK-V01","accession":"JG-F01","slip_ref":"SIGN-V01"}'
python3 -m app call read-directions --body '{"request_id":"ASK-V01"}'
```
