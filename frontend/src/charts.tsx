import React, { useEffect, useMemo, useState } from 'react';
import ReactEChartsCore from 'echarts-for-react/lib/core';
import echarts from './echarts-core';

// 包一层，固定使用按需引入的 echarts 核心实例
function ReactECharts(props: { option: any; style?: React.CSSProperties }) {
  const [dark, setDark] = useState(() => Boolean(document.querySelector('.theme-nocturne')));
  useEffect(() => {
    const app = document.querySelector('.app');
    if (!app) return;
    const update = () => setDark(app.classList.contains('theme-nocturne'));
    update();
    const observer = new MutationObserver(update);
    observer.observe(app, { attributes: true, attributeFilter: ['class'] });
    return () => observer.disconnect();
  }, []);
  const themedOption = useMemo(() => applyChartTheme(props.option, dark), [props.option, dark]);
  return <ReactEChartsCore echarts={echarts} option={themedOption} notMerge style={props.style} />;
}

// 统一的颜色主题
const CHART_COLORS = [
  '#0072b2', '#009e73', '#e69f00', '#d55e00', '#cc79a7',
  '#56b4e9', '#7b8cde', '#8f6fbd', '#4f9d8d', '#c9853b'
];

const CHART_THEME = {
  textStyle: {
    fontFamily: '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", system-ui, sans-serif'
  },
  animation: true,
  animationDuration: 800,
  animationEasing: 'cubicOut'
};

function applyChartTheme(option: any, dark: boolean) {
  const text = dark ? '#edf2f7' : '#26312c';
  const muted = dark ? '#9ba9b8' : '#667166';
  const border = dark ? '#344150' : '#d8d0c1';
  const split = dark ? 'rgba(155, 169, 184, 0.16)' : 'rgba(102, 113, 102, 0.14)';
  const axis = (value: any) => value ? {
    ...value,
    axisLabel: { ...value.axisLabel, color: muted, fontFamily: CHART_THEME.textStyle.fontFamily },
    nameTextStyle: { ...value.nameTextStyle, color: muted, fontFamily: CHART_THEME.textStyle.fontFamily },
    axisLine: { ...value.axisLine, lineStyle: { ...value.axisLine?.lineStyle, color: border } },
    splitLine: { ...value.splitLine, lineStyle: { ...value.splitLine?.lineStyle, color: split } }
  } : value;
  const mapAxis = (value: any) => Array.isArray(value) ? value.map(axis) : axis(value);
  const radar = option.radar ? {
    ...option.radar,
    axisName: { ...option.radar.axisName, color: muted, fontFamily: CHART_THEME.textStyle.fontFamily },
    name: {
      ...option.radar.name,
      textStyle: { ...option.radar.name?.textStyle, color: muted, fontFamily: CHART_THEME.textStyle.fontFamily }
    },
    splitLine: { ...option.radar.splitLine, lineStyle: { ...option.radar.splitLine?.lineStyle, color: split } }
  } : undefined;
  return {
    ...option,
    backgroundColor: 'transparent',
    textStyle: { ...option.textStyle, color: text, fontFamily: CHART_THEME.textStyle.fontFamily },
    title: option.title ? { ...option.title, textStyle: { ...option.title.textStyle, color: text, fontFamily: CHART_THEME.textStyle.fontFamily } } : undefined,
    legend: option.legend ? { ...option.legend, textStyle: { ...option.legend.textStyle, color: muted, fontFamily: CHART_THEME.textStyle.fontFamily } } : undefined,
    xAxis: mapAxis(option.xAxis),
    yAxis: mapAxis(option.yAxis),
    radar,
    series: Array.isArray(option.series) ? option.series.map((series: any) => ({
      ...series,
      label: series.label ? {
        ...series.label,
        color: typeof series.label.color === 'string' && series.label.color.startsWith('var(') ? muted : series.label.color
      } : series.label
    })) : option.series
  };
}

// ===== 平台分布饼图 =====
interface PlatformDistributionProps {
  data: Array<{ name: string; count: number; percent: number }>;
}

export function PlatformDistributionChart({ data }: PlatformDistributionProps) {
  if (!data || data.length === 0) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const option = {
    ...CHART_THEME,
    title: {
      text: '平台分布',
      left: 'center',
      top: 10,
      textStyle: {
        fontSize: 18,
        fontWeight: '600'
      }
    },
    tooltip: {
      trigger: 'item',
      formatter: '{b}<br/>样本数: {c}<br/>占比: {d}%',
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' }
    },
    legend: {
      orient: 'vertical',
      right: 8,
      top: 'center',
      itemWidth: 12,
      itemHeight: 8,
      textStyle: { fontSize: 11 },
      formatter: (name: string) => {
        const item = data.find(d => d.name === name);
        const compactName = name.length > 8 ? `${name.slice(0, 8)}...` : name;
        return item ? `${compactName} (${item.count})` : compactName;
      }
    },
    series: [{
      name: '平台分布',
      type: 'pie',
      radius: ['42%', '70%'],
      center: ['31%', '55%'],
      itemStyle: {
        borderRadius: 3,
        borderWidth: 1
      },
      label: {
        show: data.length <= 6,
        formatter: '{b}\n{d}%',
        fontSize: 11
      },
      labelLine: { show: data.length <= 6 },
      emphasis: {
        label: { fontSize: 14, fontWeight: 'bold' },
        itemStyle: { shadowBlur: 20, shadowColor: 'rgba(0, 0, 0, 0.5)' }
      },
      data: data.map((item, index) => ({
        value: item.count,
        name: item.name,
        itemStyle: { color: CHART_COLORS[index % CHART_COLORS.length] }
      }))
    }]
  };

  return <ReactECharts option={option} style={{ height: '400px', width: '100%' }} />;
}

// ===== 类型雷达图 =====
interface CategoryRadarProps {
  categories: string[];
  datasets: Array<{ name: string; values: number[] }>;
}

export function CategoryRadarChart({ categories, datasets }: CategoryRadarProps) {
  if (!categories.length || !datasets.length) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const option = {
    ...CHART_THEME,
    title: {
      text: '类型雷达',
      left: 'center',
      top: 10,
      textStyle: { fontSize: 18, fontWeight: '600' }
    },
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' }
    },
    legend: {
      bottom: 10,
      left: 'center',
      textStyle: { fontSize: 12 }
    },
    radar: {
      indicator: categories.map(name => ({ name, max: 100 })),
      shape: 'polygon',
      center: ['50%', '55%'],
      radius: '65%',
      splitNumber: 4,
      name: {
        textStyle: { fontSize: 12, fontWeight: '500' }
      },
      splitLine: {
        lineStyle: { color: 'rgba(128, 128, 128, 0.2)' }
      },
      splitArea: {
        show: true,
        areaStyle: {
          color: ['rgba(114, 172, 209, 0.05)', 'rgba(114, 172, 209, 0.1)']
        }
      }
    },
    series: datasets.map((dataset, index) => ({
      name: dataset.name,
      type: 'radar',
      data: [{
        value: dataset.values,
        name: dataset.name,
        areaStyle: {
          color: CHART_COLORS[index % CHART_COLORS.length],
          opacity: 0.3
        },
        lineStyle: {
          width: 2,
          color: CHART_COLORS[index % CHART_COLORS.length]
        },
        symbol: 'circle',
        symbolSize: 6
      }]
    }))
  };

  return <ReactECharts option={option} style={{ height: '400px', width: '100%' }} />;
}

// ===== 关键词分布图 =====
interface KeywordCloudProps {
  keywords: Array<{ name: string; count: number }>;
}

export function KeywordCloudChart({ keywords }: KeywordCloudProps) {
  if (!keywords || keywords.length === 0) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const option = {
    ...CHART_THEME,
    title: {
      text: '关键词分布 (Top 20)',
      left: 'center',
      top: 10,
      textStyle: { fontSize: 18, fontWeight: '600' }
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' },
      formatter: '{b}: {c} 次'
    },
    grid: {
      left: '15%',
      right: '10%',
      top: '15%',
      bottom: '5%'
    },
    xAxis: {
      type: 'value',
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      splitLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.1)' } }
    },
    yAxis: {
      type: 'category',
      data: keywords.map(k => k.name).reverse(),
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      axisLabel: { fontSize: 11 }
    },
    series: [{
      type: 'bar',
      data: keywords.map(k => k.count).reverse(),
      itemStyle: {
        borderRadius: [0, 3, 3, 0],
        color: CHART_COLORS[0]
      },
      emphasis: {
        itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0, 0, 0, 0.5)' }
      },
      label: {
        show: true,
        position: 'right',
        fontSize: 10,
        color: 'var(--text-muted)'
      }
    }]
  };

  return <ReactECharts option={option} style={{ height: '500px', width: '100%' }} />;
}

// ===== 类型-平台热力图 =====
interface CategoryPlatformHeatmapProps {
  platforms: string[];
  categories: string[];
  data: Array<[number, number, number]>;
}

export function CategoryPlatformHeatmap({ platforms, categories, data }: CategoryPlatformHeatmapProps) {
  if (!platforms.length || !categories.length || !data.length) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const maxValue = Math.max(...data.map(d => d[2]), 1);

  const option = {
    ...CHART_THEME,
    title: {
      text: '类型-平台热力图',
      left: 'center',
      top: 10,
      textStyle: { fontSize: 18, fontWeight: '600' }
    },
    tooltip: {
      position: 'top',
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' },
      formatter: (params: any) => {
        const [pIdx, cIdx, value] = params.data;
        return `${platforms[pIdx]}<br/>${categories[cIdx]}: ${value}`;
      }
    },
    grid: {
      left: '15%',
      right: '5%',
      top: '15%',
      bottom: '15%'
    },
    xAxis: {
      type: 'category',
      data: platforms,
      splitArea: { show: true },
      axisLabel: { fontSize: 11, rotate: 30 }
    },
    yAxis: {
      type: 'category',
      data: categories,
      splitArea: { show: true },
      axisLabel: { fontSize: 11 }
    },
    visualMap: {
      min: 0,
      max: maxValue,
      calculable: true,
      orient: 'horizontal',
      left: 'center',
      bottom: '0%',
      inRange: {
        color: ['#f0f9ff', '#bae6fd', '#7dd3fc', '#38bdf8', '#0284c7', '#0369a1']
      },
      textStyle: { fontSize: 11 }
    },
    series: [{
      name: '热度',
      type: 'heatmap',
      data: data,
      emphasis: {
        itemStyle: {
          shadowBlur: 10,
          shadowColor: 'rgba(0, 0, 0, 0.5)'
        }
      }
    }]
  };

  return <ReactECharts option={option} style={{ height: '450px', width: '100%' }} />;
}

// ===== 趋势变化折线图 =====
interface TrendLineProps {
  xAxis: string[];
  series: Array<{ name: string; data: number[] }>;
}

export function TrendLineChart({ xAxis, series }: TrendLineProps) {
  if (!xAxis.length || !series.length) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const option = {
    ...CHART_THEME,
    title: {
      text: '趋势变化',
      left: 'center',
      top: 10,
      textStyle: { fontSize: 18, fontWeight: '600' }
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' }
    },
    legend: {
      bottom: 10,
      left: 'center',
      textStyle: { fontSize: 12 }
    },
    grid: {
      left: '10%',
      right: '10%',
      top: '15%',
      bottom: '15%'
    },
    xAxis: {
      type: 'category',
      data: xAxis,
      boundaryGap: false,
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      axisLabel: { fontSize: 11 }
    },
    yAxis: {
      type: 'value',
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      splitLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.1)' } }
    },
    series: series.map((s, index) => ({
      name: s.name,
      type: 'line',
      data: s.data,
      smooth: true,
      symbol: 'circle',
      symbolSize: 6,
      lineStyle: {
        width: 3,
        color: CHART_COLORS[index % CHART_COLORS.length]
      },
      areaStyle: {
        color: CHART_COLORS[index % CHART_COLORS.length],
        opacity: 0.12
      },
      emphasis: {
        focus: 'series',
        itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0, 0, 0, 0.5)' }
      }
    }))
  };

  return <ReactECharts option={option} style={{ height: '400px', width: '100%' }} />;
}

// ===== 质检多维雷达图 =====
interface QualityRadarProps {
  dimensions: Array<{ name: string; score: number }>;
}

export function QualityRadarChart({ dimensions }: QualityRadarProps) {
  if (!dimensions.length) {
    return <div style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无多维评分</div>;
  }

  const option = {
    ...CHART_THEME,
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' }
    },
    radar: {
      indicator: dimensions.map((d) => ({ name: d.name, max: 100 })),
      radius: '65%',
      splitNumber: 4,
      axisName: { fontSize: 11, color: 'var(--text-muted)' },
      splitLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.2)' } },
      splitArea: { areaStyle: { color: ['rgba(128,128,128,0.03)', 'rgba(128,128,128,0.06)'] } }
    },
    series: [{
      type: 'radar',
      data: [{
        value: dimensions.map((d) => d.score),
        name: '本章评分',
        areaStyle: { color: 'rgba(84, 112, 198, 0.25)' },
        lineStyle: { color: CHART_COLORS[0], width: 2 },
        itemStyle: { color: CHART_COLORS[0] }
      }]
    }]
  };

  return <ReactECharts option={option} style={{ height: '320px', width: '100%' }} />;
}

// ===== 类型热度柱状图 =====
interface DistributionBarProps {
  categories: string[];
  counts: number[];
  title?: string;
}

export function DistributionBarChart({ categories, counts, title = '类型热度分布' }: DistributionBarProps) {
  if (!categories.length || !counts.length) {
    return <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>暂无数据</div>;
  }

  const option = {
    ...CHART_THEME,
    title: {
      text: title,
      left: 'center',
      top: 10,
      textStyle: { fontSize: 18, fontWeight: '600' }
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: 'rgba(50, 50, 50, 0.9)',
      borderColor: '#666',
      textStyle: { color: '#fff' },
      formatter: '{b}: {c}'
    },
    grid: {
      left: '10%',
      right: '10%',
      top: '15%',
      bottom: '10%'
    },
    xAxis: {
      type: 'category',
      data: categories,
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      axisLabel: {
        fontSize: 10,
        interval: 0,
        rotate: 35,
        formatter: (value: string) => value.length > 7 ? `${value.slice(0, 7)}...` : value
      }
    },
    yAxis: {
      type: 'value',
      axisLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.3)' } },
      splitLine: { lineStyle: { color: 'rgba(128, 128, 128, 0.1)' } }
    },
    series: [{
      type: 'bar',
      data: counts.map((count, index) => ({
        value: count,
        itemStyle: {
          color: CHART_COLORS[index % CHART_COLORS.length],
          borderRadius: [3, 3, 0, 0]
        }
      })),
      emphasis: {
        itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0, 0, 0, 0.5)' }
      },
      label: {
        show: true,
        position: 'top',
        fontSize: 10,
        color: 'var(--text-muted)'
      }
    }]
  };

  return <ReactECharts option={option} style={{ height: '400px', width: '100%' }} />;
}
