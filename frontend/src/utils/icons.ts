export const CATEGORY_ICONS = [
  'Food', 'Van', 'ShoppingBag', 'Ticket', 'FirstAidKit', 'House', 'Reading', 'Present',
  'Cellphone', 'Lightning', 'MoreFilled', 'Money', 'Medal', 'Briefcase', 'TrendCharts', 'Tickets',
  'Star', 'Coffee', 'ShoppingCart', 'Bicycle', 'OfficeBuilding', 'Notebook', 'Basketball', 'Headset',
  'Suitcase', 'CollectionTag', 'Wallet', 'Coin', 'Bell', 'Flag', 'Football', 'Goblet', 'IceCream',
  'Pear', 'Smoking', 'Sunny', 'Trophy', 'Dish', 'ForkSpoon', 'KnifeFork', 'Burger', 'Dessert', 'Bowl',
  'Mug', 'Grape', 'Watermelon', 'Apple', 'Chicken', 'Sugar', 'Watch', 'Umbrella', 'Key',
  'School', 'Ship',
]

export const CATEGORY_COLORS = [
  '#FF9F43', '#4DA3FF', '#FF6B81', '#A55EEA', '#FF5C5C', '#2BC48A', '#3B82F6', '#F97316',
  '#06B6D4', '#8B5CF6', '#94A3B8', '#22C55E', '#10B981', '#14B8A6', '#0EA5E9', '#F43F5E',
  '#F59E0B', '#E879F9', '#84CC16', '#64748B',
]

export function resolveIcon(name?: string | null): string {
  return name && CATEGORY_ICONS.includes(name) ? name : 'CollectionTag'
}
