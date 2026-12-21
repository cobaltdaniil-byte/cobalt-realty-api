export type StatusKind = "ticket" | "subscription" | "payout" | "referral" | "delivery";

const statusLabels:Record<StatusKind,Record<string,string>>={
 ticket:{open:"Открыто",pending:"Ожидает ответа",closed:"Закрыто"},
 subscription:{active:"Активна",inactive:"Не активна",cancelled:"Отменена"},
 payout:{pending:"Ожидает выплаты",paid:"Выплачена",rejected:"Отклонена"},
 referral:{registered:"Ожидает проверки",approved:"Одобрено",paid:"Выплачено",rejected:"Отклонено"},
 delivery:{pending:"В очереди",sent:"Отправлено",cancelled:"Отменено"}
};

export function statusLabel(kind:StatusKind,status?:string|null):string{
 if(!status)return "—";
 return statusLabels[kind][status]??status;
}
