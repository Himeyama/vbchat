# vbchat

ワンルームで話すチャット。左下の欄にメッセージを打つと、頭の上に吹き出しが出ます。座れるのは椅子・ベッド（2人）・トイレの4席で、部屋の中を歩けます（床を押すか WASD。カメラはドラッグか矢印キー、ホイールかピンチで寄り引き）。
1部屋の定員は席の数と同じ4人で、5人目からは閲覧のみになります。人物は出ず、発言もできませんが、発言と部屋の様子は見られます。空きが出ると「入室する」ボタンが出ます。
ただし名前が「ひかり」の人は満員でも入れて、代わりにいちばん長くいる人が閲覧のみになります（名前は誰でも名乗れます）。
- 画面からの通信が約10秒途絶えると退室になります。
- 入室する前の発言は表示しません（記録は D1 に残ります）。
- `/min` と打つと体が小さくなります。席を立つか歩くと元に戻ります。
- 発言は `**太字**`・`*斜体*`・`` `コード` ``・`# 見出し`（`##`・`###`）が使えます。

- `?room=名前` で部屋を分けます（指定が無ければ `main`）。
- ビルドの要らない three.js の画面（`public/`）と、Cloudflare Workers（`src/worker.js`）で動きます。
- 席と配信は Durable Objects、発言の記録は D1。
- ログインはありません。URL を知っている人は誰でも入れます。

## コマンド

Node.js 20 で動くよう、wrangler は 4.40.0 に固定しています。

```powershell
npm install
```

手元で開く（http://localhost:8787/）:

```powershell
npm run dev
```

コミット・push・公開をまとめて行う（https://vbchat.hikari-dev.com/）:

```powershell
.\scripts\release.ps1 "fix: 直した内容"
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

### 喫茶店（前の部屋）

今の画面では使っていません。形と灯りは `scripts/build_room.py` にあり、`public/room.glb` と `public/textures/light.webp` を書き出します。`public/layout.json` も喫茶店の席で上書きするので、試すときは出力先を `public` 以外にしてください。

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup -P scripts/build_room.py -- 出力先
```

### ワンルーム（今の部屋）

風呂なしのワンルーム（5.92 × 3.17 m、約18.8㎡）は `scripts/build_apartment.py` にあります。席と歩けない所は `public/layout.json` に手で書いているので、家具を動かしたら合わせて直します。

```powershell
.\scripts\fetch_apartment.ps1 renders\apartment\assets
```

ベイクして、`public/apartment.glb` と `public/textures/apartment_light_room.webp`（壁・天井・床）、`apartment_light_things.webp`（それ以外）を書き出す（陰影は2つ目の UV。明るさは 4 で割ってある）。同時に、マウスで回して見られる `renders/apartment/viewer.html` も作ります（ダブルクリックで開けます）:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup -P scripts/build_apartment.py -- renders/apartment/assets public bake
```

静止画と `.blend` を `renders/apartment/` に出す。末尾に `fast` を付けると粗く速く出ます:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup -P scripts/build_apartment.py -- renders/apartment/assets renders/apartment render
```

素材は Poly Haven（CC0）の `laminate_floor_02`・`plastered_wall`・`ash_veneer`・`rough_linen`・`cotton_jersey`・`suburban_garden` です。

## 素材

街・モケット・木や壁の写真素材は、前の喫茶店のものです。

- ガラスの向こうの日本の街（店名は架空）は `scripts/build_street.py` が作り、日差しと影を焼きます。写真素材は Poly Haven の `asphalt_floor`・`plaster_grey_04`・`red_brick_03`・`square_brick_paving`（diff の 1k を1つのフォルダーに置く）、空は `kloofendal_48d_partly_cloudy_puresky` を 2048×1024 にした `public/textures/sky.jpg`。

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup -P scripts/build_street.py -- 写真素材のフォルダー public
```

末尾に `render` を付けると、焼かずに静止画 `renders/street.png` を出します。

- 歩く動きは nambu-simulator の `gait.js`。
- 写真素材は [Poly Haven](https://polyhaven.com/)（CC0）: `hinoki_planks`・`dark_wooden_planks`・`brick_wall_13`・`dark_wood`・`white_plaster_02`
- 人のモデル `public/avatar.vrm` は、ひかり作（VRM 1.0 ライセンス、クレジット表記が必要）


街の車は mint.gg の CC0 のモデル、道路標識の輪郭と自動販売機の絵は nambu-simulator のものです（`assets/`）。
