export type Role = "sender" | "receiver" | "technical_reviewer";

export const CATEGORIES = [
  "Fly ash", "Bottom ash", "Blast furnace slag", "Steel slag", "Bagasse", "Rice husk",
  "Foundry sand", "Scrap metal", "Waste heat", "Other industrial by-products",
] as const;
export type Category = (typeof CATEGORIES)[number];

export const PHYSICAL_STATES = ["powder", "granular", "lumpy", "sludge", "fibrous", "solid_pieces", "thermal", "other"] as const;

export const REVIEW_STATUSES = [
  "Technical review pending", "Information complete", "More information required", "Laboratory verification recommended",
] as const;

export type Me = { id: string; email: string; role: Role; display_name: string; org_name: string | null };

export type SellerSealed = { seller_alias: string };
export type SellerDisclosed = {
  legal_entity_name: string; plant_address: string | null; facility_code: string | null;
  contact_name: string | null; contact_phone: string | null; contact_email: string | null; facility_id: string;
};

export type Listing = {
  id: string; title: string; material_category: Category; raw_description: string | null;
  quantity_tonnes: string; unit_price_inr: string | null; physical_state: string | null;
  moisture_pct: string | null; purity_pct: string | null; chemical_composition: Record<string, number> | null;
  available_from: string | null; status: string; review_status: string; is_sample: boolean;
  normalized: { material: string | null; category: string; source: string | null; physical_form: string | null } | null;
  normalization_method: "llm" | "rules" | null;
  district: string; state: string; industry: string | null; is_owner: boolean;
  disclosure: "sealed" | "disclosed";
  seller: SellerSealed | SellerDisclosed;
  location: { lat: number; lon: number; precision: string };
  documents: { id: string; filename: string; content_type: string; size_bytes: number }[];
  document_count?: number; sealed_notice?: string;
};

export type Component = { score: number; weight: number; contribution: number; explanation: string };
export type Match = {
  listing_id: string; composite_score: number;
  tier: "Potential Match" | "Requires Technical Verification" | "Insufficient Information";
  components: Record<"material" | "quantity" | "specification" | "price" | "proximity", Component>;
  flags: string[]; missing_fields: string[]; disclaimer: string;
};
export type LandedCost = {
  road_distance_km: string; distance_basis: string; freight_rate_inr_per_tkm: string;
  material_price_inr_per_t: string; freight_cost_inr_per_t: string; delivered_cost_inr_per_t: string;
  required_quantity_t: string; total_estimated_cost_inr: string; freight_rate_label: string;
};
export type Transport = {
  mode_key: string | null; mode_label: string; feasibility: number; payload_per_trip_t: number | null;
  trips: number | null; lane_economics_index: number | null; rationale: string[]; caveats: string[];
  alternatives: { mode_label: string; suitability: number; trips: number; payload_per_trip_t: number }[];
};
export type Candidate = {
  listing: Listing; match: Match;
  route: { distance_km: number; duration_min: number; precision: string; source: string } | null;
  landed_cost: LandedCost | null; landed_cost_unavailable_reason: string | null;
  transport: Transport;
  engagement: { liked: boolean; shortlisted: boolean; quote_status: string | null; disclosed: boolean };
  is_lowest_delivered: boolean;
};
export type Requirement = {
  id: string; title: string; material_category: Category; quantity_tonnes: string; min_lot_tonnes: string | null;
  max_price_inr: string; origin_label: string; latitude: number; longitude: number; radius_km: string;
  end_use: string | null; required_specs: Record<string, unknown>; status: string; created_at: string;
};
export type MatchResponse = {
  requirement: Requirement; weights: Record<string, number>; disclaimer: string;
  freight_rate: { value_inr_per_tkm: string; label: string };
  routing: { status: "ok" | "partial" | "unavailable"; message: string | null; reason?: string };
  recommended_feasible_deals: { listing_id: string; rank: number; feasibility_rank_score: number;
    rank_components: Record<string, number> }[];
  not_ranked: { listing_id: string; reason: string }[];
  candidates: Candidate[];
  excluded_by_hard_constraints: { count: number; reasons: string[] };
};
export type Quote = {
  id: string; requirement_id: string; listing_id: string; quantity_tonnes: string; proposed_price_inr: string | null;
  delivery_window: string | null; message: string | null; status: "Pending" | "Accepted" | "Rejected" | "Completed";
  sender_response: string | null; created_at: string; updated_at: string;
  cost_snapshot: { route: { distance_km: number; duration_min: number } | null; landed_cost?: LandedCost;
                   freight_rate_inr_per_tkm: string; freight_rate_label: string; routing_status?: { message: string } } | null;
  listing?: Listing; requirement?: { title: string; origin_label: string; end_use: string | null; quantity_tonnes: string };
};

export function isDisclosed(s: Listing["seller"]): s is SellerDisclosed {
  return "legal_entity_name" in s;
}
