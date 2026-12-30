-- 誰が発言したかを調べられるように、接続元を残す
ALTER TABLE messages ADD COLUMN ip TEXT;
ALTER TABLE messages ADD COLUMN user_agent TEXT;
