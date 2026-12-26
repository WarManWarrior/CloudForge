/**
 * The price list and formula behind the dry-run estimate. Must match
 * _estimate_monthly_cost in src/cloudforge/deploy/terraform_compiler.py;
 * cost.test.ts compares the two.
 */
export const prices = {
  FARGATE_VCPU_HOUR_USD: 0.04048,
  FARGATE_GB_HOUR_USD: 0.004445,
  ALB_HOUR_USD: 0.0225,
  ALB_LCU_HOUR_USD: 0.008,
  ECR_GB_MONTH_USD: 0.1,
  CLOUDWATCH_LOG_GB_USD: 0.5,
  PUBLIC_IPV4_HOUR_USD: 0.005,
  HOURS_PER_MONTH: 730,
  DEFAULT_ECR_GB: 0.5,
  DEFAULT_LOG_GB_PER_MONTH: 1,
  DEFAULT_LCU: 1,
};

export interface MonthlyCost {
  containers: number;
  loadBalancer: number;
  publicIps: number;
  imagesAndLogs: number;
  total: number;
}

export function monthlyCost(cpu: number, memory: number, tasks: number): MonthlyCost {
  const hours = prices.HOURS_PER_MONTH;
  const containers =
    (prices.FARGATE_VCPU_HOUR_USD * (cpu / 1024) + prices.FARGATE_GB_HOUR_USD * (memory / 1024)) * hours * tasks;
  const loadBalancer = (prices.ALB_HOUR_USD + prices.ALB_LCU_HOUR_USD * prices.DEFAULT_LCU) * hours;
  const publicIps = prices.PUBLIC_IPV4_HOUR_USD * hours * tasks;
  const imagesAndLogs =
    prices.ECR_GB_MONTH_USD * prices.DEFAULT_ECR_GB + prices.CLOUDWATCH_LOG_GB_USD * prices.DEFAULT_LOG_GB_PER_MONTH;
  return {
    containers,
    loadBalancer,
    publicIps,
    imagesAndLogs,
    total: containers + loadBalancer + publicIps + imagesAndLogs,
  };
}

export function dollars(value: number): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD" });
}
