import type { ReactNode, ButtonHTMLAttributes } from 'react';import clsx from 'clsx';
export function Button({children,className,...props}:ButtonHTMLAttributes<HTMLButtonElement>){return <button className={clsx('btn',className)} {...props}>{children}</button>}
export function Badge({children,tone='neutral'}:{children:ReactNode;tone?:'neutral'|'green'|'amber'|'red'|'blue'}){return <span className={`badge badge-${tone}`}>{children}</span>}
export function Card({children,className}:{children:ReactNode;className?:string}){return <section className={`card ${className??''}`}>{children}</section>}
export function PageTitle({title,description,action}:{title:string;description:string;action?:ReactNode}){return <div className="page-title"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>}
export function EmptyState({title,detail}:{title:string;detail:string}){return <div className="empty"><strong>{title}</strong><span>{detail}</span></div>}
