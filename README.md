# vbchat

喫茶店で話すチャット。左下の欄にメッセージを打つと、頭の上に吹き出しが出ます。4人席に座るほか、店内を歩けます（床を押すか WASD・矢印キー）。
1部屋に入れるのは4人までで、5人目は「満員です」と表示されます。
ただし名前が「ひかり」の人は満員でも入れて、代わりにいちばん長くいる人が退店になります（名前は誰でも名乗れます）。
- 発言は `**太字**`・`*斜体*`・`` `コード` ``・`# 見出し`（`##`・`###`）が使えます。

- `?room=名前` で部屋を分けます（指定が無ければ `main`）。
- ビルドの要らない three.js の画面（`public/`）と、Cloudflare Workers（`src/worker.js`）で動きます。
- 席と配信は Durable Objects、発言の記録は D1。
- ログインはありません。URL を知っている人は誰でも入れて、部屋の直近30件を読めます。

## コマンド

Node.js 20 で動くよう、wrangler は 4.40.0 に固定しています。

```powershell
npm install
```

手元で開く（http://localhost:8787/）:

```powershell
npm run dev
```

公開する:

```powershell
npm run deploy
```

発言を新しい順に50件見る:

```powershell
npm run log
```

発言をすべて消す（元に戻せません）:

```powershell
npm run clear
```

## 部屋の作り直し

形と灯りは `scripts/build_room.py` にあります。Blender で陰影を焼いて、`public/room.glb` と `public/textures/light.png` を書き出します。

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup -P scripts/build_room.py -- public
```

## 素材

- 写真素材は [Poly Haven](https://polyhaven.com/)（CC0）: `hinoki_planks`・`dark_wooden_planks`・`brick_wall_13`・`dark_wood`・`white_plaster_02`
- 人のモデル `public/avatar.vrm` は、ひかり作（VRM 1.0 ライセンス、クレジット表記が必要）
- モケットの畝と窓の外の景色は `public/app.js` で描いています。

