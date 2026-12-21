"""默认分类与关键词规则。"""
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models import Category, Ledger

DEFAULT_CATEGORIES: list[tuple[str, str, str, str, int]] = [
    # (name, type, icon, color, sort)
    ("餐饮", "expense", "Food", "#FF9F43", 1),
    ("交通", "expense", "Van", "#4DA3FF", 2),
    ("购物", "expense", "ShoppingBag", "#FF6B81", 3),
    ("娱乐", "expense", "Ticket", "#A55EEA", 4),
    ("医疗", "expense", "FirstAidKit", "#FF5C5C", 5),
    ("居住", "expense", "House", "#2BC48A", 6),
    ("学习", "expense", "Reading", "#3B82F6", 7),
    ("人情", "expense", "Present", "#F97316", 8),
    ("通讯", "expense", "Cellphone", "#06B6D4", 9),
    ("生活缴费", "expense", "Lightning", "#8B5CF6", 10),
    ("其他", "expense", "MoreFilled", "#94A3B8", 11),
    ("工资", "income", "Money", "#22C55E", 1),
    ("奖金", "income", "Medal", "#10B981", 2),
    ("兼职", "income", "Briefcase", "#14B8A6", 3),
    ("理财", "income", "TrendCharts", "#0EA5E9", 4),
    ("红包", "income", "Present", "#F43F5E", 5),
    ("报销", "income", "Tickets", "#F59E0B", 6),
    ("其他", "income", "MoreFilled", "#94A3B8", 7),
]

# 关键词 -> 分类名（支出 / 收入）
EXPENSE_KEYWORDS: dict[str, str] = {
    "餐饮": "早餐 早饭 午餐 午饭 晚餐 晚饭 夜宵 吃饭 咖啡 奶茶 外卖 火锅 烧烤 零食 水果 买菜 面包 蛋糕 下午茶 食堂 聚餐 饮料 餐 饭 吃 喝",
    "交通": "打车 出租车 地铁 公交 高铁 火车 机票 飞机 加油 停车 滴滴 单车 路费 车费 交通 过路费",
    "购物": "买衣服 衣服 鞋子 裤子 购物 淘宝 京东 拼多多 商场 日用品 化妆品 包包 耳机 数码 手机",
    "娱乐": "电影 游戏 充值 KTV 唱歌 会员 视频 演出 门票 旅游 玩 剧本杀",
    "医疗": "医院 买药 药 看病 挂号 体检 牙医 诊所",
    "居住": "房租 租金 物业 住宿 酒店 民宿",
    "学习": "买书 书 课程 学费 培训 考试 文具 资料",
    "人情": "红包 礼物 请客 份子 送礼 人情",
    "通讯": "话费 流量 宽带 网费 电话费",
    "生活缴费": "水费 电费 燃气 煤气 物业费 暖气 缴费",
}
INCOME_KEYWORDS: dict[str, str] = {
    "工资": "工资 薪水 发薪 月薪 薪资",
    "奖金": "奖金 年终奖 提成 绩效",
    "兼职": "兼职 外快 稿费 私活",
    "理财": "利息 分红 收益 基金 股票 存款 理财",
    "红包": "红包 份子钱 礼金",
    "报销": "报销 补贴 补助",
}
REFUND_KEYWORDS = ("退货", "退款", "退回", "退了", "退我", "返还", "退钱", "退费")
INCOME_KEYWORDS_ALL = ("工资", "到账", "收入", "奖金", "红包", "利息", "分红", "稿费", "兼职", "收益", "报销", "补贴", "中奖", "薪水", "发薪", "卖出", "赚了", "收了", "收款")
EXPENSE_KEYWORDS_ALL = ("花了", "花费", "花", "买了", "买", "消费", "支出", "支付", "付了", "付", "交了", "交", "充了", "充值", "用了", "吃", "打车", "请客", "给了")


def seed_categories(db: Session, ledger: Ledger) -> None:
    existing = db.query(Category).filter(Category.ledger_id == ledger.id).count()
    if existing:
        return
    now = utcnow()
    for name, ctype, icon, color, sort in DEFAULT_CATEGORIES:
        db.add(
            Category(
                ledger_id=ledger.id,
                name=name,
                type=ctype,
                icon=icon,
                color=color,
                is_system=True,
                is_active=True,
                sort_order=sort,
                created_at=now,
                updated_at=now,
            )
        )
    db.flush()


def suggest_category_name(text: str, tx_type: str) -> str | None:
    """按关键词最长匹配给出分类名，仅作建议，不创建分类。"""
    if tx_type == "refund":
        return None
    mapping = INCOME_KEYWORDS if tx_type == "income" else EXPENSE_KEYWORDS
    best_name: str | None = None
    best_len = 0
    for cat_name, words in mapping.items():
        for w in words.split():
            if w and w in text and len(w) > best_len:
                best_name = cat_name
                best_len = len(w)
    return best_name
