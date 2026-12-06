export type SourceStatus = 'connected'|'credentials_pending'|'disabled'|'error';
export type VerificationStatus = 'discovered'|'source_checked'|'property_matched'|'details_verified'|'availability_pending'|'available'|'unavailable'|'host_confirmed';
export type Role = 'owner'|'admin'|'operator'|'analyst'|'viewer';
export interface ApiEnvelope<T>{data:T;meta?:{page?:number;page_size?:number;total?:number};}
export interface Source {id:string;name:string;kind:string;status:SourceStatus;last_sync_at?:string|null;}
export interface AcquisitionTask {id:string;kind:string;status:'queued'|'running'|'succeeded'|'failed'|'dead';created_at:string;updated_at?:string;}
export interface Property {id:string;name:string;address?:string|null;area?:string|null;bedrooms?:number|null;bathrooms?:number|null;max_guests?:number|null;source_count?:number;verification_status:VerificationStatus;last_verified_at?:string|null;}
export interface SessionUser {id:string;name:string;email:string;role:Role;permissions:string[];}
