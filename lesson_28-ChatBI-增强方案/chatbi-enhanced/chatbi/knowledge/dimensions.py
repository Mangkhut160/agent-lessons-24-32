"""实体 / 维度词典：区域展开、枚举映射。与语义缓存抽槽共用同一份。"""

REGION_PROVINCES = {
    "华东": ["上海", "江苏", "浙江", "安徽", "福建", "江西", "山东"],
    "华南": ["广东", "广西", "海南"],
    "华北": ["北京", "天津", "河北", "山西", "内蒙古"],
    "华中": ["河南", "湖北", "湖南"],
    "西南": ["四川", "重庆", "贵州", "云南", "西藏"],
    "西北": ["陕西", "甘肃", "青海", "宁夏", "新疆"],
    "东北": ["辽宁", "吉林", "黑龙江"],
}

PROVINCE_TO_REGION = {
    province: region
    for region, provinces in REGION_PROVINCES.items()
    for province in provinces
}

CATEGORY_ALIASES = {
    "手机": "手机",
    "手机类": "手机",
    "电子产品": "电子产品",
    "平板": "平板",
    "电脑": "电子产品",
    "服装": "服装",
    "食品": "食品",
    "家居": "家居",
}

BRAND_ALIASES = {
    "华为": "华为",
    "华威": "华为",
    "huawei": "华为",
    "小米": "小米",
    "苹果": "苹果",
    "apple": "苹果",
    "OPPO": "OPPO",
    "vivo": "vivo",
    "三星": "三星",
}

PAYMENT_ALIASES = {
    "支付宝": "alipay",
    "alipay": "alipay",
    "微信": "wechat",
    "微信支付": "wechat",
    "wechat": "wechat",
    "信用卡": "credit_card",
    "银行转账": "bank_transfer",
}

ORDER_STATUS_ALIASES = {
    "待付款": "pending",
    "已付款": "paid",
    "已支付": "paid",
    "已发货": "shipped",
    "已完成": "completed",
    "已取消": "cancelled",
    "取消": "cancelled",
}

PRODUCT_STATUS_ALIASES = {
    "在售": "active",
    "上架": "active",
    "下架": "inactive",
}

TIME_PATTERNS = {
    "昨天": {"kind": "relative_days", "start_offset": -1, "end_offset": 0, "label": "昨天"},
    "今日": {"kind": "relative_days", "start_offset": 0, "end_offset": 1, "label": "今天"},
    "今天": {"kind": "relative_days", "start_offset": 0, "end_offset": 1, "label": "今天"},
    "上周": {"kind": "previous_week", "label": "上周"},
    "本周": {"kind": "week_to_date", "label": "本周"},
    "本月": {"kind": "month_to_date", "label": "本月"},
    "上月": {"kind": "last_month", "label": "上月"},
    "最近7天": {"kind": "relative_days", "start_offset": -7, "end_offset": 0, "label": "最近7天"},
    "最近3个月": {"kind": "relative_days", "start_offset": -90, "end_offset": 0, "label": "最近3个月"},
}

DEFAULT_VALUE_ENTRIES = [
    # 区域词：库里没有单列，枚举展开
    *[{"text": region, "table": "orders", "column": "shipping_province",
       "canonical": region, "expand": provinces, "kind": "region"}
      for region, provinces in REGION_PROVINCES.items()],
    *[{"text": p, "table": "orders", "column": "shipping_province",
       "canonical": p, "expand": [p], "kind": "province"}
      for p in PROVINCE_TO_REGION],
    *[{"text": alias, "table": "categories", "column": "category_name",
       "canonical": canon, "expand": [canon], "kind": "category"}
      for alias, canon in CATEGORY_ALIASES.items()],
    *[{"text": alias, "table": "products", "column": "brand",
       "canonical": canon, "expand": [canon], "kind": "brand"}
      for alias, canon in BRAND_ALIASES.items()],
    *[{"text": alias, "table": "payments", "column": "payment_method",
       "canonical": canon, "expand": [canon], "kind": "payment"}
      for alias, canon in PAYMENT_ALIASES.items()],
    *[{"text": alias, "table": "orders", "column": "status",
       "canonical": canon, "expand": [canon], "kind": "order_status"}
      for alias, canon in ORDER_STATUS_ALIASES.items()],
]
