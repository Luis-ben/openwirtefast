import React from 'react';
import ReactEChartsCore from 'echarts-for-react/lib/core';
import echarts from './echarts-core';

// 包一层，固定使用按需引入的 echarts 核心实例
function ReactECharts(props: { option: any; style?: React.CSSProperties }) {
  return <ReactEChartsCore echarts={echarts} option={props.option} style={props.style} />;
}

// 统一的颜色主题
const CHART_COLORS = [
  '#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de',
  '#3ba272', '#fc8452', '#9a60b4', '#ea7ccc', '#d87a80',
  '#8d98b3', '#e5cf0d', '#97b552', '#95706d', '#dc69aa'
];

const CHART_THEME = {
  textStyle: {
    fontFamily: 'system-ui, -apple-system, sans-serif'
  },
  animation: true,
  animationDuration: 800,
  animationEasing: 'cubicOut'
};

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
      right: 20,
      top: 'center',
      textStyle: { fontSize: 12 },
      formatter: (name: string) => {
        const item = data.find(d => d.name === name);
        return item ? `${name} (${item.count})` : name;
      }
    },
    series: [{
      name: '平台分布',
      type: 'pie',
      radius: ['45%', '75%'],
      center: ['35%', '55%'],
      itemStyle: {
        borderRadius: 10,
        borderColor: '#fff',
        borderWidth: 3
      },
      label: {
        show: true,
        formatter: '{b}\n{d}%',
        fontSize: 11
      },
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
        borderRadius: [0, 5, 5, 0],
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 1, y2: 0,
          colorStops: [
            { offset: 0, color: CHART_COLORS[0] },
            { offset: 1, color: CHART_COLORS[4] }
          ]
        }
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
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: CHART_COLORS[index % CHART_COLORS.length] + '40' },
            { offset: 1, color: CHART_COLORS[index % CHART_COLORS.length] + '05' }
          ]
        }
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
      axisLabel: { fontSize: 11, rotate: 30 }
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
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: CHART_COLORS[index % CHART_COLORS.length] },
              { offset: 1, color: CHART_COLORS[index % CHART_COLORS.length] + '80' }
            ]
          },
          borderRadius: [5, 5, 0, 0]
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
