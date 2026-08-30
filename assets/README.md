# 演示素材（assets/）

用于"上传视频"演示模式的真实泳池素材，均来自 Wikimedia Commons（可自由使用，保留署名）。

## videos/

| 文件 | 内容 | 视角 | 来源 | 许可 |
|---|---|---|---|---|
| `backstroke_race.webm` | 女子 200m 仰泳决赛，多名泳者，泳池全景 | 高处侧视（类似场馆监控） | [Commons](https://commons.wikimedia.org/wiki/File:Girls_Open_200_Backstroke_Finals_A.webm) | CC BY 3.0 |
| `germia_pool_drone.webm` | Germia 室外泳池 | 无人机俯瞰（顶部视角参考） | [Commons](https://commons.wikimedia.org/wiki/File:Germia_pool_from_the_drone.webm) | CC BY-SA 4.0 |
| `outdoor_pool_1.webm` | 室外泳池环境 | 侧视 | [Commons](https://commons.wikimedia.org/wiki/File:Outdoor_swimming_pool_1_2019-09-13.webm) | CC BY-SA 4.0 |
| `backflip_into_pool.webm` | 3 米台后翻跳水（入水水花） | 侧视 | [Commons](https://commons.wikimedia.org/wiki/File:Backflip_into_pool_from_3_metres.webm) | CC BY-SA 4.0 |
| `front_crawl_above_water.webm` | 自由泳水上近景 | 水上侧视 | [Commons](https://commons.wikimedia.org/wiki/File:Front_Crawl_Above_Water.webm) | CC BY-SA 4.0 |

## 已知局限（与文献一致的发现）

- COCO 预训练的通用 YOLO 对**水中半浸没泳者召回率低**（front_crawl 近景仅偶尔检出）；`backstroke_race` 可检出 14-21 人（含池边人员）。真实部署需用泳者/溺水数据微调（如 [Figshare 水下溺水数据集](https://figshare.com/articles/dataset/Underwater_Drowning_Detection_Dataset/29497235)）。
- 危险行为（溺水/抽筋）的完整演示请用**演示模式**（合成场景，脚本化行为）；这些真实素材用于验证真实视频链路（解码→YOLO 跟踪→FSM→告警）。
