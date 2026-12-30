# Strands harnessで図入りのスライドを作る

Claude Codeで使うJinno Slide KitのSkillを[Strands harness](https://strandsagents.com/docs/user-guide/harness/)に読み込ませ、黒いテーマのスライドを10〜12枚作ります。エージェントが図を描き、検査結果やページの画像を見て修正します。エラー・警告がともに0件になればPDFとPowerPointに書き出せます。毎回完成するとは限りません。

|実行場所|ファイルと役割|
|---|---|
|AgentCore Runtime|app.py が create_harness() でエージェントを作り、Skillを読み込み、Bedrockを呼び出します。read は取得済みのZIPから参照資料と作例を読み、fetch.py は Strands の公式サイトから資料を取得します。|
|AgentCore Code Interpreter|runner.py がモデルの書いたPythonで図を作り（figures）、原稿を描画・検査します（check）。view のPNGをRuntimeがモデルに返します。build でキットと pdf.mjs がPPTXとPDFを出力します。|
|ローカルのPC|pack.sh と pack.py が依存ファイルをまとめ、cdk/ が環境を作ります。invoke.py で依頼を送り、結果を受け取ります。results.py はRuntimeとCLIの両方でS3への保存と取り出しに使います。|

作図コードにはRuntimeのAWS認証情報を渡しません。会話と、依頼ごとの原稿・図・検査結果はS3に保存します。同じセッションIDで続きを頼むと会話を引き継ぎます。Code Interpreterのセッションが終了していれば、保存した原稿と図を新しいセッションに戻してから直します。

## 準備と料金

- macOSで確認。Git、curl、tar、shasum、uv、Node.js 24、pnpm、Google Chrome、AWS CLI v2を用意します。Chromeが標準の場所にない場合は環境変数 CHROME_PATH に実行ファイルを指定します。
- AWSの検証用アカウントで us-east-1 のCDK bootstrapを済ませ、スタックの作成・削除、S3の読み書き、AgentCore Runtimeの呼び出しができる認証情報を用意します。Bedrockの米国内推論プロファイル us.anthropic.claude-haiku-5-5 が使えることも確認してください。
- 2026年12月にWeb検索を有効にし、Haiku 5.5でAmazon S3の紹介資料を12枚作りました。新規生成は約276秒（推論料約0.054米ドル）、同じセッションでの見出し変更は約27秒（約0.017米ドル）、Runtime停止後にS3から復元して再度変更したときは約38秒（約0.017米ドル）でした。時間はCLIの起動から成果物の取得までです。各1回の実測で、モデルや入力によって変動します。Web検索、Runtime、Code Interpreter、S3、ログなどは別料金です。
- ローカルとRuntimeではPython 3.14を使います。ローカルのPythonと依存パッケージは uv が用意します。Code InterpreterのPythonはAWS側で決まっていて、2026年12月の実行時は3.12.16でした。
- 作りたいスライドは実行時に文章で渡します。prompt.txt は作り方の指示で、テーマや枚数の条件もここに書いてあります。fetch の取得先は strandsagents.com に限定しています。別の題材を調べる場合は下記のWeb検索を有効にします。依頼文、会話、生成物、操作記録がS3に保存されるため、秘密情報は含めないでください。

## Harnessの設定とWeb検索

strands-harness 0.8.0 の create_harness を使います。スライド作成の指示は instructions、Skillの場所は skills で渡します。会話は SnapshotSessionManager でS3に保存します。Runtime上のシェル、ファイル操作、サブエージェント、長期記憶は使いません。

検索はデフォルトでは無効です。2回目のデプロイに `-c webSearch=true` を加えると、[組み込みの web_search](https://strandsagents.com/docs/user-guide/harness/tools/web-access/) と、[AgentCore Web Search](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeWebSearch.html) の呼び出し権限が有効になります。検索は1回の依頼につき4回までです。[検索料金](https://aws.amazon.com/bedrock/agentcore/pricing/)と検索結果を読むための推論料が別途かかる場合があります。

例えば「Amazon S3のストレージクラスの選び方を紹介するスライドを作ってください。AWS公式資料を検索し、裏付けられない数値は使わないでください」と依頼できます。検索語は外部に送られ、検索結果の抜粋とURLは trial.json の sources に残ります。検索結果はページ全文ではありません。発表前に出典と内容を確認してください。

## 1. ZIPを作る

このREADMEのあるディレクトリから実行します。公開キットのコミット 72b3b8c を取得し、Chromeで作例59枚を描画します。最終行に表示される一時ディレクトリを次の手順で使います。

```sh
export UV_PYTHON=3.14
sh pack.sh
```

```sh
export ZIP_DIR='最終行に表示されたディレクトリに置き換える'
ls "$ZIP_DIR"/*.zip
cd cdk
pnpm install --frozen-lockfile
pnpm test
(
  unset AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
  export AWS_EC2_METADATA_DISABLED=true AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null CDK_DISABLE_VERSION_CHECK=1
  pnpm run synth
  pnpm run synth -c runtimeKey=runtime-v1.zip
  pnpm run synth -c runtimeKey=runtime-v1.zip -c sonnet=true -c webSearch=true
)
cd ..
```

synth はこのサブシェル内だけAWSの認証設定を外して実行します。

## 2. 一時環境をデプロイする

同じシェルで検証用のAWSプロファイルを選択してください。既存の StrandsSlideAgent スタックがない環境で実行します。まず非公開の暗号化S3バケットと削除用の補助リソースを作り、3ファイルを転送してからRuntimeとIAMロールを追加します。

```sh
export AWS_REGION=us-east-1
aws sts get-caller-identity --query Account --output text
aws cloudformation list-stacks --query "StackSummaries[?StackName=='StrandsSlideAgent' && StackStatus!='DELETE_COMPLETE'].StackStatus"
```

対象アカウントと空の一覧を確認します。2回のデプロイでそれぞれIAMの変更が表示されたら内容を確認して承認します。コマンドが失敗したら次に進まず、状態を確認してください。

```sh
cd cdk
pnpm exec cdk deploy StrandsSlideAgent
bucket=$(aws cloudformation describe-stacks --stack-name StrandsSlideAgent --query "Stacks[0].Outputs[?OutputKey=='BundleBucket'].OutputValue" --output text)
for file in runtime-v1.zip bundle-kit.zip bundle-skill.zip; do
  aws s3 cp "$ZIP_DIR/$file" "s3://$bucket/$file" --only-show-errors || break
done
aws s3 ls "s3://$bucket/"
```

3つのZIPがそろったことを確認し、cdk ディレクトリで続けます。

```sh
pnpm exec cdk deploy StrandsSlideAgent -c runtimeKey=runtime-v1.zip
cd ..
```

Sonnet 5.5も使う場合はモデルの利用権を確認し、2回目のdeployに -c sonnet=true を加えます。再デプロイ時もruntimeKeyを指定してください。省略するとRuntimeが削除されます。

両方のモデルとWeb検索を有効にする場合は、上の2回目のdeployを次に置き換えてください。既存のSDK版から移る場合は先に旧版の結果を取得し、旧スタックの片付け後に新しいZIPで始めてください。

```sh
pnpm exec cdk deploy StrandsSlideAgent -c runtimeKey=runtime-v1.zip -c sonnet=true -c webSearch=true
cd ..
```

## 3. スライドを作る

作りたいスライドを文章で渡します。

```sh
uv run invoke.py 'Strands Agentsの紹介スライドを作ってください。発表者は山田 花子です。'
```

最初にセッションIDが表示されます。端末をスリープさせずに待つと、結果が output/セッションID/1/ に保存されます。長い依頼文はファイルに書いて `"$(cat brief.txt)"` のように渡せます。依頼文は2000文字までです。Strands Agents以外の題材ではWeb検索を有効にしてください。

### 続きを頼む

表示されたセッションIDを付けて、直したいことを書きます。

```sh
uv run invoke.py --session セッションID '3枚目の見出しをもっと短くしてください'
```

続けて同じIDで、前の依頼を指す言い方もできます。

```sh
uv run invoke.py --session セッションID 'さっき直した見出しを、質問の形にしてください'
```

前回までの会話と原稿を引き継いで直します。結果は output/セッションID/2/ のように依頼ごとに分かれ、前の版は残ります。何日か空けても、スタックを残していれば同じセッションIDで続けられます。別のスライドを作るときは --session を付けずに実行します。

Sonnetを有効にした環境では `--model sonnet` を付けられます。続きの依頼では前回と同じモデルを使います。

### 結果を確認する

完成すると slides.pdf、slides.pptx、slides.md がそろいます。trial.json の `workspace` は新規作成なら `new`、作業環境の再利用なら `reused`、S3から復元した場合は `restored` です。書き出しの成否は `built` で確認できます。trial.json に回答と操作履歴、history/d*/report.json に検査結果が入ります。質問だけの依頼や途中で止まった依頼では、PDFとPPTXは保存しません。生成されたPythonをローカルで実行しないでください。

通信が切れたときは、数分待ってから最新の結果を取得できます。推論はやり直しません。

```sh
uv run invoke.py --session セッションID --fetch
```

1つのセッションで同時に受け付ける依頼は1件です。会話と原稿は同じバケットに保存されます。検証用の単一ユーザーを想定しています。セッションIDによる利用者ごとのアクセス制御は実装していません。

### ローカルのテスト

AWSには接続しません。

```sh
uv run test_session.py
```

## 4. 片付ける

結果をローカルに保存できたことを確認してから実行します。専用バケットの中身もすべて削除され、過去のセッションは続けられなくなります。削除確認に応答し、最後にスタックが一覧に残っていないことと、バケットの検索結果が0件になったことを確認します。バケット一覧の確認には一覧取得権限が必要です。CDK bootstrapとサービスが作ったログは削除対象外です。

```sh
cd cdk
pnpm exec cdk destroy StrandsSlideAgent -c runtimeKey=runtime-v1.zip
aws cloudformation list-stacks --query "StackSummaries[?StackName=='StrandsSlideAgent' && StackStatus!='DELETE_COMPLETE'].StackStatus"
aws s3api list-buckets --query "length(Buckets[?Name=='$bucket'])"
cd ..
```

## ライセンス

このサンプルのコードは [MITライセンス](LICENSE) で提供します。同梱フォントやビルド時に取得する素材にはそれぞれの利用条件が適用されます。

[Jinno Slide Kit](https://github.com/yuu551/jinno-slide-kit/tree/72b3b8c) はMITです。作例内の製品ロゴと人物写真は対象外です。[作例の注意事項](https://github.com/yuu551/jinno-slide-kit/blob/72b3b8c/examples/gallery/strands-ecosystem/NOTICE.txt)も確認してください。Noto Sans JPとJetBrains MonoはSIL OFL 1.1です。後者の許諾文と著作権表示は font/ にあります。ChromiumはBSD形式のライセンスと各同梱コンポーネントのライセンスに従います。約113MBの bundle-kit.zip を含め、生成したZIPは再配布しないでください。
