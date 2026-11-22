# Acme Render Console：单容器构建

```sh
docker build -t web_acme_render_console:v1 .
docker run -d --name tpctf-acme -p 127.0.0.1:18080:8080 web_acme_render_console:v1
docker exec tpctf-acme /usr/local/bin/flag.sh 'TPCTF{test-uuid}'
curl http://127.0.0.1:18080/healthz
```

该镜像在一个 Docker 容器中启动 Nginx 和 QEMU/TCG；只有容器端口 8080 对外映射。QEMU 客体里运行 Node 服务，平台创建容器后执行 `/usr/local/bin/flag.sh` 注入动态 Flag。外层脚本将 Flag 写入 `/answers/flag`，客体经只读 9p 挂载读取。容器启动时无需预置答案，也不要求 KVM、特权模式或 Docker Compose。
