'use client'

import { useEffect, useState } from 'react'
import { Popover } from 'antd'
import {
  CaretDownFilled, CloseCircleFilled, EnvironmentOutlined, LeftOutlined,
} from '@ant-design/icons'
import {
  HOT_CITIES, PROVINCE_CITIES, CITY_DISTRICT_SEPARATOR,
  districtsOfCity, findProvinceOfCity,
} from '@/lib/cities'

interface CityPickerProps {
  value?: string
  onChange: (v?: string) => void
}

/**
 * 城市 = 点击弹出「省份 → 城市 → 区县」级联卡片：
 * 左列选省，右侧网格选市；有区县数据的城市点市后右侧切换为区县网格
 * （首项「全市」直接选市）；直辖市点击省份即选中；顶部有热门城市快捷区。
 */
export default function CityPicker({ value, onChange }: CityPickerProps) {
  const [open, setOpen] = useState(false)
  const [province, setProvince] = useState<string | null>(null)
  // 面板内正在浏览区县的城市；null = 显示城市网格
  const [browseCity, setBrowseCity] = useState<string | null>(null)

  // 每次展开时回到当前选择的层级：左侧定位到所属省份，
  // 若已选区县则直接展示该城市的区县面板（并高亮所选区县），而不是退回城市列表
  useEffect(() => {
    if (open) {
      const raw = value ?? ''
      const sep = raw.indexOf(CITY_DISTRICT_SEPARATOR)
      const city = (sep > 0 ? raw.slice(0, sep) : raw) || null
      setProvince(findProvinceOfCity(city))
      setBrowseCity(city && districtsOfCity(city) ? city : null)
    }
  }, [open, value])

  const select = (city: string) => {
    onChange(city)
    setOpen(false)
  }

  /** 打开某个城市：有区县数据 → 进入第三级并同步左侧省份高亮；否则直接选中 */
  const openCity = (city: string) => {
    if (districtsOfCity(city)) {
      setBrowseCity(city)
      setProvince(findProvinceOfCity(city))
    } else {
      select(city)
    }
  }

  /** chip 高亮：值等于该城市，或是「城市·区县」组合 */
  const isActiveCity = (city: string) =>
    value === city || (value?.startsWith(`${city}${CITY_DISTRICT_SEPARATOR}`) ?? false)

  const clear = (e: React.MouseEvent) => {
    e.stopPropagation()
    onChange(undefined)
  }

  const trigger = (
    <button
      type="button"
      className="match-city-trigger"
      data-testid="match-city-trigger"
    >
      <span className={value ? 'match-city-text has-value' : 'match-city-text'}>
        <EnvironmentOutlined style={{ marginRight: 6 }} />
        {value || '期望城市'}
      </span>
      {value && (
        <CloseCircleFilled
          className="match-city-clear"
          data-testid="match-city-clear"
          onClick={clear}
        />
      )}
      <CaretDownFilled style={{ fontSize: 10, color: 'var(--text-quaternary)' }} />
    </button>
  )

  const cities = province ? (PROVINCE_CITIES.find((p) => p.province === province)?.cities ?? []) : []
  const districts = browseCity ? districtsOfCity(browseCity) : null

  const cityChips = (
    <div className="match-city-chips">
      {cities.map((c) => (
        <button
          key={c}
          type="button"
          className={`match-city-chip${isActiveCity(c) ? ' active' : ''}`}
          data-testid="match-city-option"
          onClick={() => openCity(c)}
        >
          {c}
        </button>
      ))}
    </div>
  )

  const districtPane = browseCity && districts && (
    <div className="match-city-districts" data-testid="match-city-districts">
      <div className="match-city-district-head">
        <button
          type="button"
          className="match-city-back"
          onClick={() => setBrowseCity(null)}
        >
          <LeftOutlined style={{ fontSize: 10 }} /> {browseCity}
        </button>
        <span className="match-city-district-hint">区县可不选，不选即按全市筛选</span>
      </div>
      <div className="match-city-chips">
        <button
          type="button"
          className={`match-city-chip${browseCity === value ? ' active' : ''}`}
          data-testid="match-city-district-all"
          onClick={() => select(browseCity)}
        >
          全市（不选区县）
        </button>
        {districts.map((d) => (
          <button
            key={d}
            type="button"
            className={`match-city-chip${`${browseCity}${CITY_DISTRICT_SEPARATOR}${d}` === value ? ' active' : ''}`}
            data-testid="match-city-district"
            onClick={() => select(`${browseCity}${CITY_DISTRICT_SEPARATOR}${d}`)}
          >
            {d}
          </button>
        ))}
      </div>
    </div>
  )

  const panel = (
    <div className="match-city-panel" data-testid="match-city-popover">
      {/* 热门城市快捷区 */}
      <div className="match-city-hot">
        <span className="match-city-cat">热门</span>
        <div className="match-city-chips">
          {HOT_CITIES.map((c) => (
            <button
              key={c}
              type="button"
              className={`match-city-chip${isActiveCity(c) || browseCity === c ? ' active' : ''}`}
              onClick={() => openCity(c)}
            >
              {c}
            </button>
          ))}
        </div>
      </div>

      <div className="match-city-divider" />

      {/* 省份 → 城市（→ 区县）两栏级联 */}
      <div className="match-city-cascade">
        <div className="match-city-provinces">
          {PROVINCE_CITIES.map((p) => (
            <button
              key={p.province}
              type="button"
              className={`match-city-province${p.province === province ? ' active' : ''}`}
              onClick={() => {
                // 直辖市：有区县数据 → 进入区县面板；没有 → 点击省份即完成选择
                if (p.cities.length === 1) {
                  const c = p.cities[0]
                  if (districtsOfCity(c)) {
                    setProvince(p.province)
                    setBrowseCity(c)
                  } else {
                    select(c)
                  }
                } else {
                  setProvince(p.province)
                  setBrowseCity(null)
                }
              }}
            >
              {p.province}
            </button>
          ))}
        </div>
        <div className="match-city-right">
          {districtPane ?? (province ? cityChips : (
            <div className="match-city-hint">先在左侧选择省份，再选具体城市</div>
          ))}
        </div>
      </div>

      {value && (
        <>
          <div className="match-city-divider" />
          <button type="button" className="match-city-clear-all" onClick={() => { onChange(undefined); setOpen(false) }}>
            清除已选（{value}）
          </button>
        </>
      )}
    </div>
  )

  return (
    <Popover
      content={panel}
      trigger="click"
      open={open}
      onOpenChange={setOpen}
      placement="bottomLeft"
      arrow={false}
      styles={{ body: { padding: 0 } }}
    >
      {trigger}
    </Popover>
  )
}
