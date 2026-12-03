# 玉名 · 矿物博物馆展签俗名词典换版

玉谷馆在北厅、东厅和研学室分别展示馆藏标本。当地旧称在不同地域有不同矿物指向，同一展品也可能正在移柜。当纸质展签更新和导览后台分别维护时，退役旧称会继续指向新展柜。玉名让两个展陈工位共同核对词典、标本移柜并签交接，访客收到可核对版本的展柜方向。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app call search-preview --body '{"query":"Where is lamp crystal?"}'
docker compose up -d --build --wait
curl http://127.0.0.1:18700/health
```

Python 3.11.2，依赖标准库。默认 Docker 为 API、网关、工作进程、快照存储与审计五容器。使用 `POST /session` 获取 Bearer token，然后 `POST /commands/search` 传 `request_id` 和 `query`。按角色查看 `GET /commands`。

| 角色 | 演示口令 | 工作 |
|---|---|---|
| admin | admin-demo | 核同义项所有权、签词典或实物移柜，维护展厅与展柜 |
| operator | operator-demo | 供俗名实证、记物理移柜、比较候选发布和出访客指引 |
| viewer | viewer-demo | 按现行版查找，拿签过的柜位凭据 |

1. 09:00 前台试搜 lamp crystal，现行字典 `GLOSS-01` 给出北厅 `CAB-A12` 的 Fluorite。
2. 收录员登记虹光别称及地方原始卡。词条经馆方复核才进入候选。
3. 采用短语预览核对替换影响。有两个同所有权范围的新词都会被拦，场景未知且有多地歧义时给候选和待补范围。
4. 馆方把旧称退役并用馆内复核单、预览摘要签 `GLOSS-02`。旧印单必须重新查。
5. 标本收进柜间移交箱后，在线只显示待展。第二工位验封，在 `CAB-A20` 重新获当前现场状态。
6. 新请求按 rainbow lamp 查到新柜，经二次确认得前台方向单。后来闭厅或变版都会标记旧方向单不再有效。

词典换版不再一刀切重打：`query-slip` 用原问句、地域和展厅沿签发链逐版复核，各版仍唯一指向原矿物且标本未移柜、展厅未闭时，旧查单可打印、已发指引单照用；任一版遇过改指、歧义、未识别，或发生过移柜、闭厅，即使恢复旧单仍作废。打印超时重试按 `request_id` 幂等，不新增单；证据不全时接口提示带原上下文重查。详见 [导览和交接](docs/visitor-flow.md#旧查单的换版复核)。

源码为 `domain/`，SQLite 业务结构在 `domain/schema.sql` 及迁移目录。管理试验与展柜指引口径见 [导览和交接](docs/visitor-flow.md)。种子初始化独立于现场记录。许可证见 [LICENSE](LICENSE)。
