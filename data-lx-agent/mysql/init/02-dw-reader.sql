-- 约束 A3：dw 库只读账号（纵深防御第二层）
CREATE USER IF NOT EXISTS 'dw_reader'@'%'
  IDENTIFIED WITH mysql_native_password BY '123456';
GRANT SELECT ON dw.* TO 'dw_reader'@'%';
FLUSH PRIVILEGES;
