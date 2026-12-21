# 已有浏览器会话的可见页面取证

保留原 manifest。已有可用取证包先复用。需要正常浏览器会话时，从本 Skill 根运行一次，禁止用其他浏览器重复试探。

```bash
python3 scripts/extract_note.py '<原始分享链接>' '<新输出目录>' --opencli
```

入口解析短链并保留参数，沿用当前 Chrome 个人资料，在独立的后台页面运行下述可见详情函数，结束释放本次页面。读取失败时不要自动转前台或重复开页。核对来源 URL、笔记 ID、正文、轮播总数与原序号。图文中的实况照片按原槽位取静态图，不将其动效当作整篇视频或语音证据。来源标记 `opencli_browser_dom`，懒加载缺项保留图号，图序或总数不明时保留 `image_order_unconfirmed`。宿主实际逐图核对后说明缺口。读取失败先看清单的 `opencli` 字段，诊断及本人登录后按原链接在新目录继续，只补缺失证据。已有取证和逐图登记不得覆盖。

未使用 OpenCLI 时，宿主若有用户正常浏览器会话，可通过环境提供的原生页面工具打开同一原链接，读取可见的标题、作者、正文、发布日期显示和图文轮播图；不读取/导出 Cookie、浏览器凭据、localStorage，不调用未核验的解析服务。页面仍不可读则停止该分支，如实报告。

先确认笔记详情本身，而不是把登录推荐弹窗或首页推荐流当作访问结论。完整页面快照可能被推荐流截断；检查当前页面的详情容器（当前常见 `.note-container`），必要时用定向快照或截图核实。若落在首页且页面上确有与原链接同一笔记 ID 的卡片，可以正常关闭可关闭的推荐登录弹窗，再点击该卡片一次进入详情；不得改用其他笔记、提交登录表单或处理验证码。没有详情、没有同 ID 卡片，或点击后仍确实受限，才记录限制；不无限重试。

在笔记详情页通过宿主的浏览器 evaluate 执行本 Skill 的 `scripts/xiaohongshu_visible_note.js`。该文件提供可直接传给 evaluate 的函数源码。将函数返回的取证对象写入 Skill 目录外的新临时 JSON，再使用新的输出目录导入：

```bash
python3 <本 skill>/scripts/extract_note.py '<原链接>' '<新的 OUTPUT_DIR>' --rendered-note '<取证 JSON>'
```

取证包形状：

```json
{
  "schema": "feipi-xiaohongshu-rendered-note-v1",
  "source_url": "https://www.xiaohongshu.com/explore/0123456789abcdef01234567",
  "note": {
    "noteId": "0123456789abcdef01234567",
    "type": "normal",
    "title": "实际可见标题",
    "desc": "实际可见正文（含换行）",
    "user": {"nickname": "实际可见作者"},
    "timeDisplay": "页面日期显示原文；不可见则省略",
    "imageList": [{"url": "https://sns-webpic-qc.xhscdn.com/实际图片路径"}]
  }
}
```

- 正文作者栏可见的公开标识写入 `user.userId`，主页从该标识规范化，省略查询参数。只取当前笔记的作者栏和时间，独立保留 `time` 与 `lastUpdateTime`。清单的 `metadata.author` 只含可用的 `nickname`、`userId`、`profile_url`。精确日期分别写入 `published_at`、`updated_at`，保留原显示文字及 `captured_at`。编辑时间不能充作发布日。
- `type=normal` 为图文，`type=video` 为视频，必须依据实际轮播或视频元素判断。作者/日期不可获得时省略，不从笔记 ID 推算发布日期。相对日期只保存 timeDisplay，不伪装精确 published_at。
- `desc` 缺失表示没读到正文；明确看到空正文才传空字符串。页面标题与介绍不作为视频转写。
- 图片按实际轮播顺序填 imageList，只包括笔记图片；排除头像、评论图标和轮播克隆项。XHS 当前常见 `.note-container .swiper-slide:not(.swiper-slide-duplicate) .note-slider-img img`，逐图核验图号/总数与 `src`，懒加载图先正常翻到该页。选择器只是当前页面示例，结构变化时重新检查可见 DOM，禁止无证据猜测图序。
- 不把封面或 CSS 背景放进 frames。函数读取站点 CDN 提供的 MP4 或 M4S 画面流。播放器使用 `blob:` 时，页面只有一个播放器才能从已观察到的页面资源选流。画面流和 M4A 独立音频分别选择，每种只有一个候选才自动采用。若有多个候选，确认与当前笔记对应后再手工填入 `video.url` 或 `video.audio_url`。时长 `video.duration` 取自播放器。导入器用 Range 按需抽帧，校验独立音频类型后交给本地 oMLX 转写。
- 脚本严格校验 source_url、原链接解析 ID 与 noteId 一致，来源标记 browser_dom；此包是宿主取证输入，脚本不会伪装成匿名页面解析。不要把全浏览器状态或任意页面对象序列化进包。

导入后仍需实际打开保存的每张图/帧，再登记 OCR/视觉观察。图片本身可能包含营销自述，摘要使用“文案称”“图上标注”等来源表述；商品参数、认证和功效不能自动视为核验事实。
