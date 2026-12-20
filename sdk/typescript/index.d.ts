export interface Result {
  status: 'ok' | 'blocked' | 'abstain' | 'error';
  answer?: string;
  sources?: string[];
  reason?: string;
  trace: string;
}
export interface WorkflowResult {
  status: string;
  id?: string;
  answer?: string;
  approval?: {id: string; endpoint: string; payload: string; expires: number};
}
export type StreamEvent = {type:'delta'; text:string} | {type:'done'; result:Omit<Result,'answer'>};
export interface Options { tool?: string; signal?: AbortSignal }
export class APIError extends Error { constructor(status:number); readonly status:number }
export class Client {
  constructor(baseUrl:string, workspace:string, token?:string);
  ask(question:string, options?:Options):Promise<Result>;
  stream(question:string, options?:Options):AsyncGenerator<StreamEvent>;
  start(question:string):Promise<WorkflowResult>;
  status(runId:string):Promise<WorkflowResult>;
  decide(runId:string, approvalId:string, approve:boolean):Promise<WorkflowResult>;
}
