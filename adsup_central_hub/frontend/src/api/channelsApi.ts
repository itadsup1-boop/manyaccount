import { apiGet, apiPost } from './http';
import type {
  ChannelOnboardingOptions,
  ChannelRegisterPayload,
  ChannelRegisterResponse,
  RegisteredChannelsResponse,
} from '../features/channels/types';

export const channelsApi = {
  getOptions: () => apiGet<ChannelOnboardingOptions>('/api/channels/onboarding/options'),
  getRegistered: () => apiGet<RegisteredChannelsResponse>('/api/channels/registered'),
  registerChannel: (payload: ChannelRegisterPayload) =>
    apiPost<ChannelRegisterResponse>('/api/channels/register', payload),
};
