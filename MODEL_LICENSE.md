# Модели и лицензии

Модели взяты из официального релиза InsightFace:
https://github.com/deepinsight/insightface/releases/tag/v0.7

- buffalo_l: det_10g.onnx (SCRFD-10GF), w600k_r50.onnx (ArcFace/ResNet50).
- antelopev2, необязательный кандидат: scrfd_10g_bnkps.onnx, glintr100.onnx.
- Код InsightFace MIT; предобученные веса имеют отдельное ограничение:
  только некоммерческие исследования. Локальный запуск не отменяет лицензию.
- Для коммерческого/рабочего внедрения необходимо согласовать лицензию модели:
  https://www.insightface.ai/solutions/face-recognition-licensing
- Источник и SHA256 установленных моделей: data/models/<model>/manifest.json.
- Детектор декодируется по принципу MIT-реализации InsightFace (Jia Guo).
  Исходник: https://github.com/deepinsight/insightface/blob/master/insightface/model_zoo/scrfd.py

Не скачивать неизвестные ONNX-модели вместо проверенных источников.


AdaFace IR50/WebFace4M:
- Код архитектуры: https://github.com/mk-minchul/AdaFace (MIT, копия LICENSE сохраняется установщиком).
- Веса авторов: https://huggingface.co/minchul/cvlface_adaface_ir50_webface4m (revision 60a65befbcf7e19284c4f3ac730f56867ed29594).
- Model card отдельно требует соблюдать лицензию обучающего датасета; MIT кода не является автоматической лицензией весов/датасета.
- Детектор SCRFD по-прежнему использует веса InsightFace с указанными выше условиями.
- Установщик сохраняет происхождение, SHA256, порядок каналов и проверку ONNX в manifest.json; фотографии пользователей туда не попадают.
