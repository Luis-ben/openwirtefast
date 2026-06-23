// 按需引入 echarts，只注册项目实际使用的图表与组件，显著减小打包体积。
import * as echarts from "echarts/core";
import { PieChart, RadarChart, BarChart, HeatmapChart, LineChart } from "echarts/charts";
import {
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  PieChart,
  RadarChart,
  BarChart,
  HeatmapChart,
  LineChart,
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

export default echarts;
