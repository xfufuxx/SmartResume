import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CITY_DISTRICTS, HOT_CITIES, PROVINCE_CITIES, districtsOfCity, findProvinceOfCity, parseCityValue,
} from '../cities.ts'

test('省份列表覆盖 31 个省级区划，无重复省份/城市', () => {
  assert.equal(PROVINCE_CITIES.length, 31)
  const provinces = PROVINCE_CITIES.map((p) => p.province)
  assert.equal(new Set(provinces).size, provinces.length)
  const seen = new Set<string>()
  for (const p of PROVINCE_CITIES) {
    for (const c of p.cities) {
      assert.ok(!seen.has(c), `城市重复：${c}`)
      seen.add(c)
    }
  }
})

test('直辖市城市列表就是自身', () => {
  for (const name of ['北京', '上海', '天津', '重庆']) {
    const p = PROVINCE_CITIES.find((x) => x.province === name)
    assert.ok(p, `缺少直辖市 ${name}`)
    assert.deepEqual(p.cities, [name])
  }
})

test('findProvinceOfCity 反查省份', () => {
  assert.equal(findProvinceOfCity('杭州'), '浙江')
  assert.equal(findProvinceOfCity('深圳'), '广东')
  assert.equal(findProvinceOfCity('北京'), '北京')
  assert.equal(findProvinceOfCity('不存在市'), null)
  assert.equal(findProvinceOfCity(null), null)
  assert.equal(findProvinceOfCity(undefined), null)
})

test('热门城市全部存在于数据集', () => {
  for (const c of HOT_CITIES) {
    assert.notEqual(findProvinceOfCity(c), null, `热门城市 ${c} 不在省份映射中`)
  }
})

test('全部城市都有区县可选（不再只有重点城市）', () => {
  const all = PROVINCE_CITIES.flatMap((p) => p.cities)
  for (const city of all) {
    const ds = districtsOfCity(city)
    assert.ok(ds && ds.length > 0, `城市 ${city} 缺少区县数据`)
  }
  assert.equal(Object.keys(CITY_DISTRICTS).length, all.length)
})

test('区县数据无重复、无脏值', () => {
  for (const [city, ds] of Object.entries(CITY_DISTRICTS)) {
    assert.equal(new Set(ds).size, ds.length, `${city} 区县重复`)
    for (const d of ds) {
      assert.ok(d.trim().length > 0, `${city} 存在空区县名`)
      assert.ok(!d.includes('·'), `${city} 区县名含分隔符：${d}`)
      assert.ok(d.length <= 12, `${city} 区县名过长：${d}`)
    }
  }
})

test('直辖市覆盖全部市辖区（北京 16 / 上海 16 / 天津 16 / 重庆 38+）', () => {
  assert.equal(districtsOfCity('北京')?.length, 16)
  assert.equal(districtsOfCity('上海')?.length, 16)
  assert.equal(districtsOfCity('天津')?.length, 16)
  assert.ok((districtsOfCity('重庆')?.length ?? 0) >= 38)
  assert.ok(districtsOfCity('重庆')?.includes('城口县'))
})

test('不设区的地级市退化为下辖街镇（东莞/中山）', () => {
  const dg = districtsOfCity('东莞') ?? []
  assert.ok(dg.length >= 30, `东莞下辖应覆盖全部街镇，实际 ${dg.length}`)
  assert.ok(dg.some((d) => d.endsWith('镇')))
  assert.ok((districtsOfCity('中山') ?? []).length >= 20)
})

test('自治州 / 县级市城市同样有第三级', () => {
  assert.ok(districtsOfCity('大理')?.includes('大理市'))
  assert.ok(districtsOfCity('义乌')?.includes('稠城街道'))
})

test('历史版本提供过的产业园区仍然可选（老值不失效）', () => {
  assert.ok(districtsOfCity('苏州')?.includes('工业园区'))
  assert.ok(districtsOfCity('成都')?.includes('天府新区'))
  assert.ok(districtsOfCity('武汉')?.includes('东湖高新区'))
  assert.ok(districtsOfCity('西安')?.includes('曲江新区'))
  assert.ok(districtsOfCity('郑州')?.includes('郑东新区'))
  assert.ok(districtsOfCity('重庆')?.includes('两江新区'))
})

test('parseCityValue 解析「城市·区县」', () => {
  assert.deepEqual(parseCityValue('上海·浦东新区'), { province: '上海', city: '上海', district: '浦东新区' })
  assert.deepEqual(parseCityValue('兰州'), { province: '甘肃', city: '兰州', district: null })
  assert.deepEqual(parseCityValue(''), { province: null, city: null, district: null })
})
