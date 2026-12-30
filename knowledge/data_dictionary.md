# 数据字典

## outlet_id 和 outlet_type 字段

outlet_id 是物理网点编号。outlet_type 是服务类型，sales 表示销售，service 表示售后。同一家门店的多种服务能产生多条记录。country_code 表示国家代码，brand 表示品牌，city 表示城市。

## has_service 与 has_sales 指标字段

网点聚合视图用 has_service 和 has_sales 分别标记售后与销售能力。1 表示具备能力，0 表示当前快照未记录该能力。两项都为 1 表示这家网点销售和售后兼备。

## 快照日期 as_of

as_of 是该批网点数据代表的统计日期。snapshot_id 是批次标识。跨月汇总要保留快照日期维度，同一网点在两个月出现不能算作两家独立门店。
