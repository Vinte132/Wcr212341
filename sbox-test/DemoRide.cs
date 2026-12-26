namespace NetSim;

/// <summary>
/// A made-up vehicle people can call. It stands in for a real addon, so nothing private is needed here.
/// The host decides who gets it. Everyone else is told the answer.
/// </summary>
public sealed class DemoRide : Component, Component.INetworkListener
{
	/// <summary>The person the ride belongs to.</summary>
	[Sync( SyncFlags.FromHost )] public Guid BelongsTo { get; set; }

	/// <summary>The person it is on its way to. Empty when it is free.</summary>
	[Sync( SyncFlags.FromHost )] public Guid GoingTo { get; set; }

	/// <summary>True: the owner can take it over from a guest. False: whoever is first keeps it.</summary>
	public bool OwnerFirst { get; set; } = true;

	[Rpc.Host]
	public void Call()
	{
		var caller = Rpc.CallerId;
		var free = GoingTo == Guid.Empty;

		if ( free || (OwnerFirst && caller == BelongsTo) )
			GoingTo = caller;
	}

	void Component.INetworkListener.OnDisconnected( Connection who )
	{
		if ( Networking.IsHost && who.Id == GoingTo )
			GoingTo = Guid.Empty;
	}
}
