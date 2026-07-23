# Data pipeline

Load one metro's POIs and Census tracts into PostGIS and index them, so the
engine has correct, real data to run against.

## Layers

| Layer | Source | Notes |
|---|---|---|
| POIs (pharmacies, schools, groceries…) | Overture Places / OSM | Filter to the region bbox; keep `category`, `name`, geometry |
| Census tracts + ACS | US Census TIGER + ACS 5-year | Population, age bands, income; join ACS tables to tract geometries |
| Building footprints (optional) | MS Building Footprints | For finer-grained population dasymetric |

## Load steps

1. **Pick the region bbox.** One metro (the defaults assume Portland, OR). Small
   enough to iterate in seconds, real enough to be representative.
2. **Pull POIs** for the bbox and load into `pois(category, name, geom)`.
3. **Pull tracts + ACS** and load into `tracts(geoid, population, pct_senior,
   median_income, geom)`.
4. **Index:** `CREATE INDEX ON pois USING GIST (geom);` and the same on `tracts`.
5. **Verify** with the query below.

## Verification query

> tracts within 2 km of any pharmacy

```sql
SELECT DISTINCT t.geoid
FROM tracts t
JOIN pois p
  ON ST_DWithin(t.geom::geography, p.geom::geography, 2000)
WHERE p.category = 'pharmacy';
```

If this returns the correct tracts for the region, the data is ready: real,
indexed spatial data for the primitives to run against.

## Relationship to the primitives

The primitives operate on in-memory GeoJSON (see `app/spatial`), so they are
testable without a database. The PostGIS layer feeds them: the data-access
module (`app/data_access.py`) queries these tables, hands GeoJSON
FeatureCollections to the same primitive functions, and returns the result. The
primitive logic does not change when the data source becomes the database — only
where the GeoJSON comes from.
