-- ChatBI 电商数据分析数据库
-- 创建数据库
CREATE DATABASE IF NOT EXISTS `ecommerce` DEFAULT CHARACTER SET = 'utf8mb4';
USE `ecommerce`;

-- 删除旧表（注意外键依赖顺序）
DROP TABLE IF EXISTS `reviews`;
DROP TABLE IF EXISTS `payments`;
DROP TABLE IF EXISTS `order_items`;
DROP TABLE IF EXISTS `orders`;
DROP TABLE IF EXISTS `products`;
DROP TABLE IF EXISTS `categories`;
DROP TABLE IF EXISTS `customers`;

-- 1. 客户表
CREATE TABLE `customers` (
  `customer_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '客户ID',
  `name` VARCHAR(50) NOT NULL COMMENT '客户姓名',
  `gender` VARCHAR(10) COMMENT '性别',
  `age` INT COMMENT '年龄',
  `city` VARCHAR(50) COMMENT '所在城市',
  `province` VARCHAR(50) COMMENT '所在省份',
  `phone` VARCHAR(20) COMMENT '手机号',
  `email` VARCHAR(100) COMMENT '邮箱',
  `register_date` DATE COMMENT '注册日期',
  `vip_level` INT DEFAULT 0 COMMENT '会员等级(0-普通,1-银卡,2-金卡,3-钻石)'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='客户信息表';

-- 2. 商品分类表
CREATE TABLE `categories` (
  `category_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '分类ID',
  `category_name` VARCHAR(50) NOT NULL COMMENT '分类名称',
  `parent_id` INT DEFAULT NULL COMMENT '父分类ID',
  `description` VARCHAR(200) COMMENT '分类描述'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品分类表';

-- 3. 商品表
CREATE TABLE `products` (
  `product_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '商品ID',
  `product_name` VARCHAR(200) NOT NULL COMMENT '商品名称',
  `category_id` INT COMMENT '所属分类ID',
  `brand` VARCHAR(50) COMMENT '品牌',
  `price` DECIMAL(10,2) NOT NULL COMMENT '单价',
  `cost_price` DECIMAL(10,2) COMMENT '成本价',
  `stock` INT DEFAULT 0 COMMENT '库存数量',
  `create_date` DATE COMMENT '上架日期',
  `status` VARCHAR(20) DEFAULT 'active' COMMENT '状态(active-在售, inactive-下架)',
  FOREIGN KEY (`category_id`) REFERENCES `categories`(`category_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品信息表';

-- 4. 订单表
CREATE TABLE `orders` (
  `order_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '订单ID',
  `customer_id` INT COMMENT '客户ID',
  `order_date` DATETIME NOT NULL COMMENT '下单时间',
  `total_amount` DECIMAL(12,2) NOT NULL COMMENT '订单总金额',
  `status` VARCHAR(20) DEFAULT 'pending' COMMENT '订单状态(pending-待付款,paid-已付款,shipped-已发货,completed-已完成,cancelled-已取消)',
  `shipping_address` VARCHAR(200) COMMENT '收货地址',
  `shipping_city` VARCHAR(50) COMMENT '收货城市',
  `shipping_province` VARCHAR(50) COMMENT '收货省份',
  FOREIGN KEY (`customer_id`) REFERENCES `customers`(`customer_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单主表';

-- 5. 订单明细表
CREATE TABLE `order_items` (
  `item_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '明细ID',
  `order_id` INT COMMENT '订单ID',
  `product_id` INT COMMENT '商品ID',
  `quantity` INT NOT NULL COMMENT '购买数量',
  `unit_price` DECIMAL(10,2) NOT NULL COMMENT '购买时单价',
  `discount` DECIMAL(5,2) DEFAULT 0 COMMENT '折扣金额',
  `subtotal` DECIMAL(12,2) NOT NULL COMMENT '小计金额',
  FOREIGN KEY (`order_id`) REFERENCES `orders`(`order_id`),
  FOREIGN KEY (`product_id`) REFERENCES `products`(`product_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单明细表';

-- 6. 支付记录表
CREATE TABLE `payments` (
  `payment_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '支付ID',
  `order_id` INT COMMENT '订单ID',
  `payment_date` DATETIME COMMENT '支付时间',
  `payment_method` VARCHAR(20) COMMENT '支付方式(alipay-支付宝, wechat-微信, credit_card-信用卡, bank_transfer-银行转账)',
  `amount` DECIMAL(12,2) NOT NULL COMMENT '支付金额',
  `status` VARCHAR(20) DEFAULT 'pending' COMMENT '支付状态(pending-待支付, completed-已完成, refunded-已退款)',
  FOREIGN KEY (`order_id`) REFERENCES `orders`(`order_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='支付记录表';

-- 7. 商品评价表
CREATE TABLE `reviews` (
  `review_id` INT PRIMARY KEY AUTO_INCREMENT COMMENT '评价ID',
  `product_id` INT COMMENT '商品ID',
  `customer_id` INT COMMENT '客户ID',
  `order_id` INT COMMENT '订单ID',
  `rating` INT COMMENT '评分(1-5)',
  `review_text` TEXT COMMENT '评价内容',
  `review_date` DATETIME COMMENT '评价时间',
  FOREIGN KEY (`product_id`) REFERENCES `products`(`product_id`),
  FOREIGN KEY (`customer_id`) REFERENCES `customers`(`customer_id`),
  FOREIGN KEY (`order_id`) REFERENCES `orders`(`order_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品评价表';
