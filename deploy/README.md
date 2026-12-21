# deploy（未来可选部署方案）

本目录**不参与开发阶段**。按要求，开发、联调、测试和验收完全不依赖 Docker 与 Docker Compose：

- 后端直接连接本机已安装并运行的 MySQL 8；
- 前端使用 Vite 本地开发服务器；
- 不需要安装 Docker，也不需要执行 `docker compose up`。

`docker-compose.yml` 仅作为未来可选的容器化部署方案预留（示例只包含 MySQL 8 服务，使用 `optional` profile，映射到 3307 避免与本机 3306 冲突）。真正进入部署阶段时，再按需补充后端/前端镜像、Nginx 反向代理与环境变量，并重新评审。

未来可选用法（当前请勿在开发中使用）：

```bash
# deploy/.env 中设置 MYSQL_ROOT_PASSWORD / MYSQL_PASSWORD
docker compose -f deploy/docker-compose.yml --profile optional up -d
```
