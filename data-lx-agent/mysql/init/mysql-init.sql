-- 数仓灵犀 MySQL 初始化脚本（挂载到 /docker-entrypoint-initdb.d）
-- 作用：容器首次启动时自动创建 meta（元数据中心）与 dw（模拟数仓）两个库

CREATE DATABASE IF NOT EXISTS `meta` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
CREATE DATABASE IF NOT EXISTS `dw`   DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
