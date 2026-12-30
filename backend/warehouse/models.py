"""V5 合成快照、市场范围和服务记录。SQLAlchemy Core 表由 seed 创建，由仓库只读使用。"""
from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table

metadata = MetaData()
snapshots = Table(
    "data_snapshots", metadata,
    Column("snapshot_id", Integer, primary_key=True),
    Column("as_of", String(10), nullable=False, unique=True),
    Column("source", String(32), nullable=False),
)
coverage = Table(
    "data_coverage", metadata,
    Column("snapshot_id", Integer, ForeignKey("data_snapshots.snapshot_id"), primary_key=True),
    Column("country_code", String(2), primary_key=True),
    Column("brand", String(20), primary_key=True),
)
outlets = Table(
    "dealer_outlets", metadata,
    Column("snapshot_id", Integer, ForeignKey("data_snapshots.snapshot_id"), primary_key=True),
    Column("country_code", String(2), primary_key=True),
    Column("brand", String(20), primary_key=True),
    Column("outlet_id", String(36), primary_key=True),
    Column("outlet_type", String(10), primary_key=True),
    Column("city", String(80), nullable=False),
    Column("name", String(128), nullable=False),
    Column("address", String(256), nullable=False),
)
VIEW = """
SELECT d.snapshot_id, s.as_of, d.country_code, d.brand, d.outlet_id,
       MAX(d.city) AS city, MAX(d.name) AS name, MAX(d.address) AS address,
       MAX(CASE WHEN d.outlet_type='sales' THEN 1 ELSE 0 END) AS has_sales,
       MAX(CASE WHEN d.outlet_type='service' THEN 1 ELSE 0 END) AS has_service
FROM dealer_outlets d JOIN data_snapshots s ON d.snapshot_id = s.snapshot_id
GROUP BY d.snapshot_id, s.as_of, d.country_code, d.brand, d.outlet_id
"""
