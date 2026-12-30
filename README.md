# vbchat

喫茶店の4人席に座って話すチャット。席に座ると、頭の上の欄からメッセージを打てます。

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

